# Lumora para Archicad

Vínculo entre Archicad y el panel de LumoraNet, construido sobre la **API JSON de Archicad**. La API viene activa desde Archicad 24 y escucha en `http://127.0.0.1:19723`.

## Requisitos

- Archicad 24 o posterior, con un proyecto abierto.
- Python 3.9 o posterior. No necesita paquetes externos.
- Complemento **Tapir**, solo si quieres publicar IFC y leer el nombre del proyecto. Sin Tapir siguen funcionando la información del modelo y la cuantificación.
- Para exportar IFC, un **conjunto de publicación** llamado `IFC` que publique en formato IFC. Puedes usar otro nombre con `--publisher-set`.

## Uso

1. Descomprime `lumora_archicad.zip`.
2. Desde esa carpeta, ejecuta:

   ```bash
   python -m lumora_archicad --web https://TU-LUMORANET/tools/
   ```

3. Se abre el navegador con el panel `Lumora para Archicad` ya vinculado. Deja la ventana de la consola abierta mientras lo uses; `Ctrl+C` cierra el vínculo.

| Opción | Uso |
| --- | --- |
| `--web` | Dirección de LumoraNet. Por defecto toma `LUMORA_WEB_URL`, o el servidor local `http://127.0.0.1:4305/tools/`. |
| `--archicad-port` | Puerto de la API JSON cuando hay varias instancias de Archicad abiertas. |
| `--publisher-set` | Conjunto de publicación que genera el IFC. |
| `--no-browser` | Muestra la dirección en lugar de abrir el navegador. |

## Qué hace desde el panel

- **Modelo:** muestra la versión de Archicad, el nombre del proyecto (con Tapir) y la cantidad de muros, columnas, vigas, losas, puertas y ventanas.
- **Cantidades:** una tabla con el total de elementos por tipo (17 tipos) y otra con cada elemento: ID, GUID, ancho, alto y espesor cuando Archicad los expone. Se pueden guardar como CSV en Archivos.
- **Enviar modelo:** publica el IFC con Tapir (`PublishPublisherSet`) y el panel lo guarda en Archivos del proyecto con tu sesión.
