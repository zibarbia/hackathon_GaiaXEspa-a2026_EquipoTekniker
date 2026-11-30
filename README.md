# Demo 112 · Acceso a datos de emergencias

Desde la carpeta `Hackaton-2026-11-30`, ejecuta:

```bash
cd Hackaton-2026-11-30

docker compose version
python3 --version
(cd eunomia-deployment && ./eunomia doctor)
```

## Primer despliegue

```bash
python3 emergency-access-service/access_service.py \
  --repo "$PWD/eunomia-deployment"
```

## Ejecución posterior

```bash
python3 emergency-access-service/access_service.py \
  --repo "$PWD/eunomia-deployment" \
  --skip-bootstrap
```

Introduce en el formulario:

- Perfil oficial: ID y contraseña no vacía.
- Perfil no oficial: ID, ciudad y documento ficticio.

## Ejecución sin formulario

Perfil oficial:

```bash
python3 emergency-access-service/access_service.py \
  --repo "$PWD/eunomia-deployment" \
  --skip-bootstrap \
  --client-id UME-Valencia \
  --client-type official \
  --datasets todos
```

Perfil no oficial:

```bash
python3 emergency-access-service/access_service.py \
  --repo "$PWD/eunomia-deployment" \
  --skip-bootstrap \
  --client-id Tekniker \
  --client-type non_official \
  --city Eibar \
  --document-id DEMO-123456 \
  --datasets todos
```

## Consultar un enlace de datos

```bash
curl -fsS 'URL_DEL_DATA_PLANE'
```

## Cerrar transferencias

```bash
python3 emergency-access-service/access_service.py \
  --repo "$PWD/eunomia-deployment" \
  --close "$PWD/emergency-access-service/runs/RUTA/acceso.json"
```


## Limitaciones y próximos pasos

Por el tiempo disponible durante el hackathon, la demo tiene estas limitaciones:

- **Identidad y permisos simulados.** No verificamos la identidad ni la condición de oficial del solicitante. El siguiente paso sería emitir credenciales verificables (VC) según sus permisos y aplicar políticas ODRL en los proveedores para exigir las credenciales correspondientes. Actualmente, el script filtra el acceso por perfil y los backends de datos no requieren autenticación directa.

- **Solicitud de acceso por terminal.** Falta desarrollar un canal fuera del espacio de datos, como una plataforma web, donde los equipos sobre el terreno puedan identificarse y solicitar información al gestor.

- **Datos sintéticos y estáticos.** Los proveedores simulan AEMET, UME y Policía. La integración con fuentes reales permitiría validar el servicio con información actualizada y escenarios más representativos.