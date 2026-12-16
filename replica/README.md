# Réplica (plan B): API y web en vereda.uma.es

Esta guía explica cómo ejecutar la API (`riscv-api`) en otra máquina (por ejemplo, un servidor de respaldo) sin el código fuente, sin compilar el núcleo C++ y sin instalar dependencias de Python.

## Plan B en vereda: qué hacer cuando cambias algo

| Servicio | Principal | Respaldo (vereda2, Rocky 9) |
|---|---|---|
| API | `http://riscv-api.ac.uma.es` | `https://vereda.uma.es/riscv-api` (contenedor Podman `riscv-api`) |
| Web | `http://riscv.ac.uma.es` | `https://vereda.uma.es/riscv/` (estáticos en `/var/www/riscv-ui`) |

`https://vereda.uma.es/` redirige (302, temporal) a la documentación de la API.

| Si cambias... | En vereda hay que... |
|---|---|
| `core/`, `api/`, `resources/`, `programs/`, `CMakeLists.txt`, `Dockerfile.api` | **Nada.** Al hacer push a `main`, GitHub Actions publica la imagen y vereda la descarga esa noche (`podman-auto-update.timer`, ~00:10). Para no esperar: `ssh vereda2 podman auto-update`. |
| `simulator_ui/` | Ejecutar **`replica/deploy-web-vereda.sh`** (Git Bash, raíz del repo): compila con `--base-href /riscv/` y sube la web. La web principal (`riscv.ac.uma.es`) se recompila y despliega aparte, como siempre (`flutter build web`, sin `--dart-define`). |

### Cómo elige servidor la web

`simulator_ui/lib/services/api_simulation_service.dart` toma las URLs al compilar:

- `API_URL` (por defecto `http://riscv-api.ac.uma.es`) y `API_FALLBACK_URL` (por defecto `https://vereda.uma.es/riscv-api`; vacío = sin respaldo).
- Al iniciar, abre la sesión en el primer servidor que responda en 5 s, y se queda en él (las sesiones viven en la memoria de cada servidor).
- Si una petición falla porque la sesión o el servidor se han perdido (404, 502-504, error de red o 30 s sin respuesta), abre una sesión nueva —en el respaldo si el principal ha caído—, repite el último `reset` (el programa vuelve a empezar) y reintenta la petición una vez.
- La copia de vereda se compila con `API_URL=https://vereda.uma.es/riscv-api` y sin respaldo: una página `https://` no puede llamar a una API `http://` (contenido mixto), así que el principal no le serviría.

Como la web y la API principales están en la misma máquina (150.214.109.57), si cae esa máquina el respaldo útil es que los alumnos entren en `https://vereda.uma.es/riscv/`. El respaldo dentro de la web cubre el caso de que solo caiga la API.

### Configuración en vereda2 (referencia)

- Unidad Quadlet: `/etc/containers/systemd/riscv-api.container` (ver la Opción B más abajo; incluye `UVICORN_ROOT_PATH=/riscv-api`). Estado: `systemctl status riscv-api`; logs: `journalctl -u riscv-api`.
- Caddy: `/etc/caddy/Caddyfile`, bloque `vereda.uma.es` (redirección de `/`, `handle_path /riscv-api/*`, `handle_path /riscv/*` y un `handle {}` con la web PHP anterior). Copias: `Caddyfile.bak-20261215` (antes de la API) y `Caddyfile.bak-20261216` (antes de la web). Tras editar: `caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile && systemctl reload caddy`.
- El certificado de `vereda.uma.es` es de la UMA y se instala a mano (`/etc/caddy/certs/`), caduca el 22/05/2027. Otro nombre de host requeriría darlo de alta en el proxy de la UMA (150.214.45.146).

## Cómo se publica la imagen

No hay que construir ni subir nada a mano. El workflow `.github/workflows/api-image.yml` construye `Dockerfile.api` en GitHub Actions cada vez que se hace push a `main` con cambios en `core/`, `api/`, `resources/`, `programs/`, `CMakeLists.txt` o `Dockerfile.api`. También se puede lanzar a mano desde la pestaña *Actions* (*Run workflow*).

La imagen queda en el registro de contenedores de GitHub (GHCR):

- `ghcr.io/luisfromero/risc-v-api:latest`: la última versión de `main`.
- `ghcr.io/luisfromero/risc-v-api:sha-<commit>`: una versión concreta, para volver atrás si hace falta.

La imagen es pública (hereda la visibilidad del repo), así que se descarga sin token.

## Configuración

| Variable de entorno | Por defecto | Uso |
|---|---|---|
| `RISCV_SESSION_TTL_SECONDS` | `7200` (2 h) | Las sesiones sin uso durante más tiempo se eliminan al crear una sesión nueva, para liberar memoria. |
| `UVICORN_ROOT_PATH` | (vacío) | Prefijo con el que el proxy publica la API, p. ej. `/riscv-api`. Necesario para que `/docs` encuentre `openapi.json`. |

Las sesiones viven en memoria: si el contenedor se reinicia o el cliente cambia de servidor, debe iniciar una sesión nueva (`POST /session/start`).

## Opción A: Docker / Docker Compose

```bash
docker compose -f docker-compose.prod.yml pull
docker compose -f docker-compose.prod.yml up -d
```

Para actualizar, se repiten los dos comandos.

## Opción B: Podman en Rocky/RHEL (actualización automática)

```bash
dnf install -y podman
podman pull ghcr.io/luisfromero/risc-v-api:latest
```

Unidad Quadlet en `/etc/containers/systemd/riscv-api.container`:

```ini
[Unit]
Description=RISC-V simulator API

[Container]
Image=ghcr.io/luisfromero/risc-v-api:latest
# Solo en local: el proxy inverso (Caddy, nginx) es quien lo expone.
PublishPort=127.0.0.1:8070:8070
Environment=RISCV_SESSION_TTL_SECONDS=7200
# Solo si se publica bajo una ruta (ver Caddy más abajo):
Environment=UVICORN_ROOT_PATH=/riscv-api
AutoUpdate=registry

[Service]
Restart=always

[Install]
WantedBy=multi-user.target
```

```bash
systemctl daemon-reload
systemctl start riscv-api
systemctl enable --now podman-auto-update.timer   # descarga y reinicia si hay imagen nueva
curl -s http://127.0.0.1:8070/docs | head -3
```

### Publicarla en una ruta con Caddy

Por ejemplo, en `https://<servidor>/riscv-api/`, dentro del bloque del sitio:

```caddy
handle_path /riscv-api/* {
	reverse_proxy 127.0.0.1:8070
}
```

`handle_path` quita el prefijo `/riscv-api` antes de pasar la petición a la API; `UVICORN_ROOT_PATH=/riscv-api` hace que la documentación (`/riscv-api/docs`) genere bien sus enlaces.
