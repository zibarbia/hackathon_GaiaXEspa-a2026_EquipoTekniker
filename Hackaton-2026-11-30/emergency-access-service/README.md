# Demo Tekniker · acceso a datos de emergencias

## Instalación y actualización en WSL

Guarda el ZIP nuevo en Descargas de Windows con el nombre `emergency-access-service.zip`.
Extrae sobre la carpeta del servicio. Se sustituyen sus archivos de programa;
las carpetas `runs` anteriores se conservan. No hace falta borrar el despliegue.

```bash
python3 -m zipfile -e /mnt/c/Users/zibarbia/Downloads/emergency-access-service.zip ~/deployments
cd ~/deployments/eunomia-deployment
python3 ../emergency-access-service/access_service.py --repo "$PWD"
```

Necesita Python 3 y Docker Compose desde Ubuntu/WSL. No necesita pip ni Jupyter.
Mantén la carpeta del servicio completa, junto al repositorio:

```text
~/deployments/
├── eunomia-deployment/
└── emergency-access-service/
    ├── access_service.py
    ├── service-config.json
    ├── emergency/
    └── patrols/
```

## Lo que ve el cliente

1. Un único mensaje «Preparando el servicio…». Los detalles de preparación
   quedan en el diagnóstico.
2. Elección del perfil:
   - **Oficial:** ID y contraseña oculta. Cualquier contraseña no vacía
     sirve en esta simulación. No se guarda.
   - **No oficial / nuevo:** ID, ciudad y documento ficticio, por ejemplo
     `DEMO-123456`. Se simula un registro aceptado; no introducir datos reales.
3. Catálogo permitido para su perfil.
4. Solicitud de datasets por números o `todos`.
5. Preparación del conector y enlaces de datos verificados.

Se habilitan todos los datasets permitidos para el perfil aunque se seleccione
solo una parte. La selección registra la necesidad del cliente.

## Perfiles y datos

| Proveedor | Datos ficticios | Oficial | No oficial |
|---|---|---|---|
| AEMET | Observaciones meteorológicas | Sí | Sí |
| UME | Incendios y recursos desplegados | Sí | Sí |
| Policía | Ubicación y disponibilidad de patrullas | Sí | No |

La fuente de patrullas es completamente ficticia y se incorpora en una
extensión separada `patrols`, conservando vuestra extensión `emergency`.
El ejemplo de UME sigue siendo de incendios, sin adaptar a inundaciones DANA.
Copernicus no está incluido.

El servicio filtra tanto el catálogo mostrado como los datasets negociados.
Si una solicitud no oficial intenta incluir patrullas, se rechaza antes de
preparar su agente. Cada combinación de ID y perfil tiene un agente consumidor
distinto. Pasar de oficial a no oficial con el mismo ID no reutiliza el agente
oficial ni revoca enlaces de solicitudes oficiales anteriores.

**El perfil y el registro son mock.** Cualquiera puede elegir oficial y usar
una contraseña: no se verifica una cuenta real. El filtro reside en este
script; todavía no hay una VC de oficial ni una restricción ODRL que imponga
ese rol en el proveedor. Los backends JSON son accesibles sin autenticación.
No utilizar datos confidenciales reales en esta demostración.

## Preparación técnica

El script reutiliza `authority`, `aemet` y `ume` y crea `police` si falta.
Usa primero las extensiones del repositorio (`extensions/<nombre>` y después
`<repo>/<nombre>`); si faltan, usa las incluidas. No modifica vuestro `.env`.
`extension_path` permite indicar la ruta de `emergency` si no está integrada.

Puertos de datos: **1510**, **1511** y **1512**. El CLI asigna los de agentes.
Mantén libre el 1512 para el nuevo proveedor.

Para omitir la preparación en posteriores solicitudes:

```bash
python3 ../emergency-access-service/access_service.py --repo "$PWD" --skip-bootstrap
```

Primero ejecuta una vez sin `--skip-bootstrap` para crear y publicar Policía.
El catálogo cubre agentes registrados en este despliegue; no es una búsqueda
global de proveedores desconocidos.

### Montaje de los wallets

Conserva el arreglo en `wallet-setup` y `wallet` de los archivos
`deployment/instances/docker-compose.agent.yaml` y
`deployment/instances/docker-compose.authority.yaml`:

```yaml
- ./../../instances/${INSTANCE}/vault/secrets/:/app/vault/secrets
```

Sustituye el montaje que solo exponía `db.json.example`. No usar `:ro` en
estos montajes de wallet. Los datos Nginx sí se montan en solo lectura.
El script detecta el patrón antiguo y se detiene sin modificar los Compose.

## Ejecución con parámetros

No oficial, sin preguntas:

```bash
python3 ../emergency-access-service/access_service.py --repo "$PWD" \
  --client-id Tekniker --client-type non_official \
  --city Eibar --document-id DEMO-123456 --datasets todos
```

Oficial; la contraseña se sigue pidiendo oculta:

```bash
python3 ../emergency-access-service/access_service.py --repo "$PWD" \
  --client-id UME-Valencia --client-type official --datasets todos
```

## Accesos y diagnóstico

El onboarding y las negociaciones se realizan con Eunomia. Para cada dataset,
se descubre el catálogo, se negocia su oferta original, se inicia HTTP_PULL y
se verifica la respuesta JSON antes de anunciar éxito.

La URL del conector corresponde al consumidor. Cada URL de datos corresponde
a una transferencia del proveedor. No se crea un servidor web adicional ni
una VC de delegación para actuar en nombre de un cliente real.

Cada ejecución escribe junto al script:

```text
runs/<fecha-hora-proceso>/acceso.json
runs/<fecha-hora-proceso>/diagnostico.log
```

El resumen incluye perfil, registro mock, agente, solicitud, contratos,
transferencias y URLs; nunca la contraseña. Se guardan con permisos restrictivos
en WSL. Los enlaces locales se abren desde el mismo ordenador.

Las transferencias siguen abiertas al salir, sin caducidad automática.
Docker debe seguir funcionando para utilizar los enlaces. Para cerrar una solicitud:

```bash
python3 ../emergency-access-service/access_service.py --repo "$PWD" \
  --close /ruta/completa/acceso.json
```

El cierre conserva agente y credenciales. No revoca su capacidad de negociar
de nuevo. Cada ejecución genera sus propias transferencias. Si una fuente
falla, se intenta cerrar los accesos parciales.

## Validación

La primera versión funcionó en el Docker/WSL de Zuhaitz: cliente Tekniker,
conector en 1604, tres registros AEMET y dos UME.
Esta revisión se verifica con pruebas simuladas de perfiles, formularios,
filtrado, negociación, cierre, fallos y carga de extensiones con el CLI real.
Queda ejecutarla con tres proveedores en vuestro Docker/WSL.
