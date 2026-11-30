#!/usr/bin/env python3
"""Guided emergency data access demo. Python standard library only."""
from __future__ import annotations

import argparse
import contextlib
from datetime import datetime, timezone
import hashlib
import getpass
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import unicodedata

HERE = Path(__file__).resolve().parent


class ServiceError(Exception):
    pass


def save_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    path.chmod(0o600)


def client_agent_name(client_id, client_type=None):
    plain = unicodedata.normalize("NFKD", client_id).encode("ascii", "ignore").decode().lower()
    slug = re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:12] or "equipo"
    identity = client_id if client_type is None else client_type + ":" + client_id
    digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:8]
    return "client-" + slug + "-" + digest


def selection(raw, count):
    if raw.strip().casefold() in ("todos", "todas", "all", "*"):
        return list(range(count))
    try:
        values = sorted(set(int(x.strip()) - 1 for x in raw.split(",")))
    except ValueError:
        raise ValueError("Escribe números separados por comas, por ejemplo 1,2, o todos.")
    if not values or any(x < 0 or x >= count for x in values):
        raise ValueError("Selecciona números que aparezcan en la lista.")
    return values


class Terminal:
    def __init__(self, color=True):
        self.stream = sys.stdout
        self.tty = sys.stdout.isatty()
        self.color = color and self.tty and "NO_COLOR" not in os.environ
        self.mute_count = 0

    def line(self, message="", color=None):
        if self.mute_count:
            return
        if color and self.color:
            message = "\033[" + color + "m" + message + "\033[0m"
        print(message, file=self.stream, flush=True)

    def heading(self, title):
        self.line()
        self.line(title, "1;36")
        self.line("─" * min(len(title) + 4, 68), "36")

    @contextlib.contextmanager
    def muted(self):
        self.mute_count += 1
        try:
            yield
        finally:
            self.mute_count -= 1

    @contextlib.contextmanager
    def task(self, title):
        if self.mute_count:
            yield
            return
        done = threading.Event()
        if self.tty:
            def animate():
                start = time.monotonic()
                while not done.wait(0.18):
                    elapsed = int(time.monotonic() - start)
                    print("\r  Preparando · " + title + " · " + str(elapsed) + " s   ", end="", file=self.stream, flush=True)
            thread = threading.Thread(target=animate, daemon=True)
            thread.start()
        else:
            self.line("  En curso · " + title)
        try:
            yield
        except BaseException:
            done.set()
            if self.tty:
                thread.join()
                print("\r" + " " * 110 + "\r", end="", file=self.stream)
            self.line("  Pendiente · " + title, "31")
            raise
        else:
            done.set()
            if self.tty:
                thread.join()
                print("\r" + " " * 110 + "\r", end="", file=self.stream)
            self.line("  Listo · " + title, "32")


class AccessService:
    def __init__(self, repo, config, run_dir, ui):
        self.repo = Path(repo).resolve()
        self.config = config
        self.run_dir = Path(run_dir).resolve()
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.ui = ui
        self.log = (self.run_dir / "diagnostico.log").open("a", encoding="utf-8", buffering=1)
        (self.run_dir / "diagnostico.log").chmod(0o600)
        self.core = None

    def note(self, text):
        self.log.write("\n[" + datetime.now(timezone.utc).isoformat() + "] " + text + "\n")

    @contextlib.contextmanager
    def quiet(self):
        with contextlib.redirect_stdout(self.log), contextlib.redirect_stderr(self.log):
            yield

    def registry(self):
        result = {}
        for file in sorted((self.repo / "instances").glob("*/instance.env")):
            values = self.core.settings.parse_dotenv(file.read_text(encoding="utf-8"))
            name = values.get("INSTANCE", file.parent.name)
            result[name] = values
        return result

    def initialize(self):
        if not (self.repo / "cli" / "eunomia" / "cli.py").is_file():
            raise ServiceError("No se encuentra el repositorio de Eunomia indicado en --repo.")
        sys.path.insert(0, str(self.repo / "cli"))
        from eunomia import ext
        ext.settings.load_env()
        groups = list(dict.fromkeys([self.config.get("extension", "emergency"),
                                    *self.config.get("provider_extensions", {}).values()]))
        paths = []
        for group in groups:
            if (self.repo / "extensions" / group / "__init__.py").is_file():
                continue
            explicit = self.config.get("extension_path") if group == self.config.get("extension", "emergency") else None
            candidates = [Path(explicit).expanduser()] if explicit else [self.repo / group, HERE / group]
            found = next((p.resolve() for p in candidates if (p / "__init__.py").is_file()), None)
            if found is None:
                raise ServiceError("No se encuentra la extensión de proveedores. Revisa la configuración del servicio.")
            paths.append(str(found))
        os.environ["EUNOMIA_EXTENSIONS"] = os.pathsep.join(paths)
        self.core = ext
        self.env = os.environ.copy()
        self.env["PYTHONPATH"] = str(self.repo / "cli") + os.pathsep + self.env.get("PYTHONPATH", "")
        self.env["PYTHONUNBUFFERED"] = "1"

    def cli(self, *arguments, check=True):
        self.note("CLI " + " ".join(arguments))
        command = [sys.executable, "-m", "eunomia", *arguments]
        try:
            completed = subprocess.run(command, cwd=str(self.repo), env=self.env,
                                       stdout=self.log, stderr=self.log, timeout=900)
        except subprocess.TimeoutExpired:
            raise ServiceError("La preparación ha superado el tiempo de espera. Consulta el diagnóstico.")
        if check and completed.returncode:
            raise ServiceError("No se ha completado una operación de Eunomia. Consulta diagnostico.log.")
        return completed.returncode

    def check_wallet_templates(self):
        for kind in ("agent", "authority"):
            path = self.repo / "deployment" / "instances" / ("docker-compose." + kind + ".yaml")
            text = path.read_text(encoding="utf-8")
            if "vault/secrets/db.json.example:/app/vault/secrets/db.json.example" in text:
                raise ServiceError("Falta el arreglo de acceso a claves en las plantillas Compose. Consulta el paso previo del README.")
            if "vault/secrets/:/app/vault/secrets:ro" in text:
                raise ServiceError("El wallet tiene sus secretos en solo lectura. Consulta el paso previo del README.")

    def ensure_instance(self, name, kind, authority=None):
        existing = self.registry().get(name)
        if existing:
            if existing.get("KIND") != kind or existing.get("LOCATION", "local") != "local":
                raise ServiceError("La instancia " + name + " existe con otro tipo o es remota. Revisa la configuración.")
            self.cli("up", name)
            if kind == "agent":
                self.cli("onboard", name, "--authority", authority)
        elif kind == "authority":
            self.cli("authority", "add", name)
        else:
            self.cli("agent", "add", name, "--authority", authority)

    def bootstrap(self):
        self.check_wallet_templates()
        with self.ui.task("Comprobando el entorno de datos"):
            self.cli(self.config.get("extension", "emergency"), "--help")
        authority = self.config["authority"]
        with self.ui.task("Preparando la autoridad de confianza"):
            self.ensure_instance(authority, "authority")
        with self.ui.task("Preparando las fuentes de información"):
            groups = dict.fromkeys([self.config.get("extension", "emergency"),
                                    *self.config.get("provider_extensions", {}).values()])
            for group in groups:
                self.cli(group, "up")
        for provider in self.config["providers"]:
            with self.ui.task("Conectando " + self.provider_label(provider)):
                self.ensure_instance(provider, "agent", authority)
                group = self.config.get("provider_extensions", {}).get(provider, self.config.get("extension", "emergency"))
                self.cli(group, "publish", provider)

    def provider_label(self, name):
        return self.config.get("provider_labels", {}).get(name, name)

    def list_catalogs(self):
        entries = []
        unavailable = []
        with self.ui.task("Consultando los datos disponibles"):
            # Retain status/show output for operators, but use structured APIs
            # and registry fields rather than parsing human-readable tables.
            self.cli("status", check=False)
            for name, values in self.registry().items():
                if values.get("KIND") != "agent" or name.startswith("client-"):
                    continue
                try:
                    with self.quiet():
                        peer = self.core.agent(name)
                        cat = self.core.catalog.Catalog(peer.url)
                        datasets = cat.datasets()
                        distributions = cat.distributions() if datasets else []
                        if datasets:
                            self.cli("catalog", "show", name, check=False)
                        for ds in datasets:
                            pull = [x for x in distributions if x.get("datasetId") == ds["id"] and
                                    (x.get("dctFormats") or x.get("dctFormat")) == "HTTP_PULL"]
                            if not any(cat.instance_for(dist["id"]) for dist in pull):
                                continue
                            title = ds.get("dctTitle") or ds["id"]
                            label = self.config.get("dataset_labels", {}).get(title, title)
                            entries.append({"provider": name, "provider_label": self.provider_label(name),
                                            "dataset_id": ds["id"], "title": title, "label": label})
                except (Exception, SystemExit) as error:
                    if isinstance(error, KeyboardInterrupt):
                        raise
                    self.note("No se pudo consultar " + name + ": " + repr(error))
                    unavailable.append(name)
        if not entries:
            raise ServiceError("Todavía no hay datos publicados y accesibles para esta demostración.")
        missing = set(self.config["providers"]) & set(unavailable)
        if missing:
            self.ui.line("  Aviso: algunas fuentes no están disponibles. Se muestran solo las consultadas.", "33")
        return entries

    def allowed_entries(self, profile, entries):
        official = profile.get("client_type") == "official"
        reserved = set(self.config.get("official_only_providers", ["police"]))
        return [entry for entry in entries if official or entry["provider"] not in reserved]

    def provision(self, client_id, selected, entries, profile=None):
        profile = profile or {"client_type": "non_official"}
        if profile.get("client_type") not in ("official", "non_official"):
            raise ServiceError("El perfil del cliente no es válido.")
        if len(self.allowed_entries(profile, entries)) != len(entries):
            raise ServiceError("La solicitud incluye información reservada para entidades oficiales.")
        consumer_name = client_agent_name(client_id, profile["client_type"])
        with self.ui.task("Preparando su conector personal"):
            self.ensure_instance(consumer_name, "agent", self.config["authority"])
        opened = []
        results = []
        try:
            with self.quiet():
                consumer = self.core.agent(consumer_name)
            sessions = {}
            for entry in entries:
                with self.ui.task("Habilitando " + entry["label"]):
                    with self.quiet():
                        name = entry["provider"]
                        if name not in sessions:
                            provider = self.core.agent(name)
                            session = self.core.exchange.Session(consumer, provider)
                            discovered = session.discover()
                            sessions[name] = (session, provider, discovered)
                        session, provider, discovered = sessions[name]
                        dataset = next((x for x in discovered if x.get("@id") == entry["dataset_id"]), None)
                        if not dataset or not dataset.get("hasPolicy"):
                            raise ServiceError("Un dataset no está autorizado o ya no está publicado para este consumidor.")
                        if "HTTP_PULL" not in self.core.exchange.formats(dataset):
                            raise ServiceError("Un dataset no admite el tipo de consulta utilizado en la demo.")
                        offer = self.core.exchange.offer(dataset["hasPolicy"][0], dataset["@id"])
                        agreement = session.negotiate(offer)
                        pids = session.request_transfer(agreement, "HTTP_PULL")
                        opened.append((session, pids))
                        body = session.start(pids)
                        url = self.core.exchange.dataplane_url(body, provider)
                        if not url:
                            raise ServiceError("La transferencia no devolvió una dirección de acceso.")
                        response = self.core.http.checked("GET", url, timeout=90)
                        content = response.json()
                        if not isinstance(content, (list, dict)):
                            raise ServiceError("El proveedor no devolvió un documento de datos válido.")
                        results.append({**entry, "data_url": url, "agreement_id": agreement,
                                        "transfer_ids": pids, "records_received": len(content) if isinstance(content, list) else 1,
                                        "provider_url": provider.url, "provider_docker_url": provider.docker_url})
        except BaseException:
            # Avoid leaving a partial set of live accesses when a later source fails.
            with self.quiet():
                for session, pids in reversed(opened):
                    try:
                        session.complete(pids)
                    except BaseException as cleanup_error:
                        self.note("No se pudo cerrar una transferencia parcial: " + repr(cleanup_error))
            raise
        report = {
            "schema": "tekniker-access-request-v1", "status": "READY", "client_id": client_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "authorization": {"mode": "MOCK_PROFILE_APPROVAL", "approved": True},
            "client_profile": {key: profile[key] for key in ("client_type", "city", "document_id") if key in profile},
            "requested_datasets": [entries[i]["dataset_id"] for i in selected],
            "access_scope": "ALL_DATASETS_ALLOWED_FOR_CLIENT_PROFILE",
            "consumer_agent": consumer_name, "connector_url": consumer.url,
            "connector_console_url": consumer.url + "/admin", "consumer_docker_url": consumer.docker_url,
            "expires_at": None, "datasets": results,
        }
        report_file = self.run_dir / "acceso.json"
        save_json(report_file, report)
        return report, report_file

    def close_access(self, report_file):
        report = json.loads(Path(report_file).read_text(encoding="utf-8"))
        if report.get("schema") != "tekniker-access-request-v1":
            raise ServiceError("El archivo no es una solicitud generada por este servicio.")
        if report.get("status") == "CLOSED":
            self.ui.line("Este acceso ya figura como cerrado.")
            return
        from eunomia.ext import Peer
        consumer = Peer(report["consumer_agent"], report["connector_url"], report["consumer_docker_url"])
        failed = []
        for dataset in report["datasets"]:
            if dataset.get("closed"):
                continue
            try:
                with self.ui.task("Cerrando " + dataset["label"]), self.quiet():
                    provider = Peer(dataset["provider"], dataset["provider_url"], dataset["provider_docker_url"])
                    self.core.exchange.Session(consumer, provider).complete(dataset["transfer_ids"])
                    dataset["closed"] = True
            except (Exception, SystemExit) as error:
                failed.append(dataset["label"])
                self.note("Cierre fallido: " + repr(error))
        report["status"] = "CLOSE_FAILED" if failed else "CLOSED"
        save_json(report_file, report)
        if failed:
            raise ServiceError("No se han podido cerrar todos los accesos. Consulta el diagnóstico y vuelve a intentarlo.")
        self.ui.line("Acceso cerrado. El conector se conserva; no se han borrado datos ni identidades.", "32")


def parser():
    p = argparse.ArgumentParser(description="Servicio guiado de acceso a datos de emergencias")
    p.add_argument("--repo", default=".", help="ruta del repositorio eunomia-deployment")
    p.add_argument("--config", default=str(HERE / "service-config.json"))
    p.add_argument("--client-id", help="ID del cliente para ejecución sin formulario")
    p.add_argument("--client-type", choices=("official", "non_official"), help="perfil simulado del cliente")
    p.add_argument("--city", help="ciudad del registro simulado")
    p.add_argument("--document-id", help="documento ficticio del registro simulado")
    p.add_argument("--datasets", default="todos", help="números separados por comas o todos, con --client-id")
    p.add_argument("--skip-bootstrap", action="store_true", help="consultar un entorno ya preparado")
    p.add_argument("--no-color", action="store_true")
    p.add_argument("--close", metavar="ACCESO_JSON", help="cerrar transferencias de un acceso anterior")
    return p


def required_text(prompt, provided=None):
    value = provided.strip() if provided is not None else ""
    while not value:
        value = input(prompt).strip()
    if len(value) > 120 or any(ord(x) < 32 for x in value):
        raise ServiceError("Usa entre 1 y 120 caracteres y evita caracteres de control.")
    return value


def collect_profile(args, ui):
    ui.heading("1 · IDENTIFICACIÓN")
    kind = args.client_type
    if kind is None:
        ui.line("  1. Entidad oficial · acceso con contraseña")
        ui.line("  2. Cliente no oficial · nuevo registro")
        while kind is None:
            choice = input("  Seleccione su perfil [1 o 2]: ").strip()
            kind = {"1": "official", "2": "non_official"}.get(choice)
            if kind is None:
                ui.line("  Seleccione 1 o 2.", "33")
    client_id = required_text("  ID de su organización o equipo: ", args.client_id)
    profile = {"client_type": kind}
    if kind == "official":
        password = ""
        while not password.strip():
            password = getpass.getpass("  Contraseña: ")
        del password
        ui.line("  Identificación aceptada · entidad oficial", "32")
    else:
        ui.line("  NUEVO REGISTRO")
        profile["city"] = required_text("  Ciudad: ", args.city)
        profile["document_id"] = required_text("  Documento (ej. DEMO-123456): ", args.document_id)
        ui.line("  Registro completado · cliente no oficial", "32")
    return client_id, profile


def main(argv=None):
    args = parser().parse_args(argv)
    ui = Terminal(not args.no_color)
    ui.heading("112 · ACCESO A DATOS PARA EMERGENCIAS")
    run_dir = HERE / "runs" / (datetime.now().strftime("%Y%m%d-%H%M%S-") + str(os.getpid()))
    service = None
    try:
        config = json.loads(Path(args.config).read_text(encoding="utf-8"))
        if not config.get("authority") or not config.get("providers"):
            raise ServiceError("La configuración debe indicar una autoridad y sus proveedores.")
        service = AccessService(args.repo, config, run_dir, ui)
        service.initialize()
        if args.close:
            service.close_access(args.close)
            return 0
        with ui.task("Preparando el servicio…"), ui.muted(), service.quiet():
            if not args.skip_bootstrap:
                service.bootstrap()
            all_entries = service.list_catalogs()
        client_id, profile = collect_profile(args, ui)
        entries = service.allowed_entries(profile, all_entries)
        if not entries:
            raise ServiceError("No hay información disponible para su perfil en este momento.")
        ui.heading("2 · INFORMACIÓN DISPONIBLE")
        for i, entry in enumerate(entries, 1):
            ui.line("  " + str(i) + ". " + entry["label"], "1")
            ui.line("     Fuente: " + entry["provider_label"])
        ui.heading("3 · SU SOLICITUD")
        if args.client_id:
            selected = selection(args.datasets, len(entries))
        else:
            while True:
                try:
                    selected = selection(input("  ¿Qué datos necesita? [números separados por comas o todos]: "), len(entries))
                    break
                except ValueError as error:
                    ui.line("  " + str(error), "33")
        if not client_id or len(client_id) > 120 or any(ord(x) < 32 for x in client_id):
            raise ServiceError("El ID debe tener entre 1 y 120 caracteres y no contener caracteres de control.")
        ui.line("  Cliente: " + client_id)
        ui.line("  Solicita: " + ", ".join(entries[i]["label"] for i in selected))
        ui.line("  AUTORIZACIÓN CONCEDIDA ", "1;32")
        ui.heading("4 · PREPARAMOS SU ACCESO")
        report, report_file = service.provision(client_id, selected, entries, profile)
        ui.heading("SU ACCESO ESTÁ LISTO")
        ui.line("  Cliente: " + client_id, "1")
        ui.line("  Conector: " + report["connector_url"], "1;32")
        ui.line("  Consola del conector: " + report["connector_console_url"])
        ui.line("  Consola de demo: usuario eunomia / contraseña eunomia")
        ui.line()
        for entry in report["datasets"]:
            ui.line("  " + entry["label"] + " · " + entry["provider_label"], "1")
            ui.line("  " + entry["data_url"], "32")
            ui.line("  Consulta verificada · " + str(entry["records_received"]) + " registros")
            ui.line()
        ui.line("  Puede abrir los enlaces de datos en el navegador de este equipo.")
        ui.line("  Las transferencias siguen abiertas. Puede cerrar esta terminal.")
        ui.line("  Esta versión no tiene caducidad automática.")
        ui.line()
        ui.line("  Resumen del acceso: " + str(report_file))
        ui.line("  Diagnóstico: " + str(run_dir / "diagnostico.log"))
        return 0
    except (KeyboardInterrupt, EOFError):
        ui.line("\nSolicitud cancelada. El entorno de datos se conserva.", "33")
        return 130
    except (Exception, SystemExit) as error:
        if service:
            service.note(repr(error))
        ui.heading("NO SE HA PODIDO COMPLETAR EL ACCESO")
        ui.line(str(error) if isinstance(error, (ServiceError, ValueError)) else "Se ha producido un error durante la preparación.", "31")
        ui.line("No se presenta como listo un acceso que no se haya verificado.")
        ui.line("Diagnóstico: " + str(run_dir / "diagnostico.log"))
        return 1
    finally:
        if service:
            service.log.close()


if __name__ == "__main__":
    raise SystemExit(main())
