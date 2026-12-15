# Replicación del contenedor de la API

Esta guía explica cómo ejecutar la API (`riscv-api`) en otra máquina (por ejemplo, un servidor de respaldo) sin el código fuente, sin compilar el núcleo C++ y sin instalar dependencias de Python.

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
