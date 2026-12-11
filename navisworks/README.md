# Lumora para Navisworks

Complemento .NET Framework 4.8 para Navisworks Manage y Simulate 2025–2026. Agrega la pestaña **Lumora** a la cinta y abre el panel de LumoraNet en un **panel acoplable WebView2**, igual que los complementos de AutoCAD, Revit y Civil 3D.

## Proyectos

| Proyecto | Contenido |
| --- | --- |
| `src/Lumora.Navisworks.Core` | Protocolo de mensajes, tablas de cantidades, dirección del panel y almacenamiento seguro de los modelos que llegan de Lumora. `netstandard2.0`, sin tipos de Autodesk y con pruebas. |
| `src/Lumora.Navisworks` | Pestaña de la cinta (`CommandHandlerPlugin`), panel acoplable (`DockPanePlugin`) con WebView2 y lectura del modelo federado. |
| `tests/Lumora.Navisworks.Tests` | Pruebas xUnit del núcleo (corren en el CI). |
| `bundle/Lumora.Navisworks.bundle` | Manifiesto del paquete para la carga automática (`ApplicationPlugins`). |

La API de Navisworks (`Autodesk.Navisworks.Api.dll`) no está publicada en NuGet: el complemento se compila en un equipo con Navisworks instalado. El CI compila y prueba solo el núcleo.

## Compilar e instalar

```bash
dotnet build navisworks/src/Lumora.Navisworks/Lumora.Navisworks.csproj -c Release -p:NavisworksDir="C:\Program Files\Autodesk\Navisworks Manage 2026"
```

1. Copia `bundle/Lumora.Navisworks.bundle` a `%APPDATA%\Autodesk\ApplicationPlugins\`.
2. Copia la salida de `bin/Release/net48/` (incluida la carpeta `en-US` con la cinta) en su carpeta `Contents/`.
3. Define `LUMORA_WEB_URL` con la URL de LumoraNet. Si no la defines, usa `http://127.0.0.1:4305/tools/navisworks/`.
4. Necesita Microsoft Edge WebView2 Runtime (viene con Windows 11).

## Uso

- Pestaña **Lumora › Abrir Lumora** de la cinta. **Recargar** vuelve a cargar el panel.
- El panel solo acepta mensajes de la página configurada y abre los enlaces externos en el navegador.

## Desde el panel

- **Modelo:** documento abierto, modelos agregados y elementos con geometría.
- **Cantidades:** una fila por modelo (archivo de origen, unidades, elementos) y el conteo de elementos por categoría.
- **Enviar modelo a Lumora:** publica el modelo federado como **NWD** (sin cambiar el archivo abierto) y el panel lo guarda en Archivos del proyecto con tu sesión.
- **Modelos › Agregar a Navisworks:** elige un modelo de Lumora (por ejemplo el IFC que creaste en Blender con Bonsai, un RVT o un DWG) y se agrega al modelo abierto. El archivo se guarda en `%LOCALAPPDATA%\Lumora\Navisworks\Modelos`: si vuelves a enviar una versión nueva con el mismo nombre, se reemplaza en disco y basta con **Inicio › Actualizar** en Navisworks.

El complemento nunca guarda credenciales de Lumora: los archivos viajan en base64 por el canal del panel y el panel los sube o descarga con tu sesión.

## Mensajes

| Acción | Entrada | Respuesta |
| --- | --- | --- |
| `hello` | — | `{ host: "Navisworks" }` |
| `info` | — | Documento, versión, elementos y detalles |
| `takeoff` | `locale` | Tablas "Modelos" y "Categorías" |
| `export` | `format: "nwd"` | `{ name, mime, base64 }` |
| `append` | `name`, `base64` | `{ message }` |
| `openUrl` | `url` (HTTPS o loopback) | `true` |

Errores: `NO_DOCUMENT`, `NO_ELEMENTS`, `FORMAT_UNSUPPORTED`, `FILE_TOO_LARGE`, `INVALID_FILE`, `EXPORT_UNSUPPORTED`, `INVALID_URL`, `UNKNOWN_ACTION`, `HOST_ERROR`.
