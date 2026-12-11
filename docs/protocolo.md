# Protocolo entre el panel y el programa

## Mensajes

Todos los transportes usan el mismo JSON:

```json
{ "type": "lumora.<programa>.<acción>", "id": "uuid", "...": "datos de la acción" }
```

Respuesta correcta:

```json
{ "type": "lumora.<programa>.<acción>.result", "id": "uuid", "ok": true, "result": {} }
```

Respuesta con error:

```json
{ "type": "lumora.<programa>.<acción>.result", "id": "uuid", "ok": false, "error": "CODIGO" }
```

`<programa>` es `sketchup`, `civil3d`, `navisworks`, `blender` o `archicad`.

## Acciones

| Acción | Datos | Resultado |
| --- | --- | --- |
| `hello` | — | `{ "host": "SketchUp" \| "Civil3D" \| "Navisworks" \| "Blender" \| "Archicad" }` |
| `info` | — | `{ host, version, document, units?, elements?, details?: { nombre: valor } }` |
| `takeoff` | `locale?` | `[{ title, columns: string[], rows: (texto \| número)[][] }]` |
| `export` | `format` (`skp`, `ifc`, `glb`, `landxml`, `nwd`) | `{ name, mime, base64 }` |
| `append` (Navisworks) | `name`, `base64` | `{ message }`: agrega el modelo de Lumora al documento abierto |
| `import` (Blender) | `name`, `base64` | `{ message }`: importa IFC (Bonsai), GLB/glTF, FBX u OBJ en la escena |
| `openUrl` | `url` (`https://` o local) | `true` |

## Códigos de error

| Código | Significado |
| --- | --- |
| `NO_DOCUMENT` | No hay modelo o dibujo abierto |
| `NO_ELEMENTS` | El modelo no tiene elementos para la acción |
| `EXPORT_UNSUPPORTED` | El formato no está disponible (por ejemplo, IFC en SketchUp gratuito) |
| `IFC_UNAVAILABLE` | Falta IfcOpenShell o Bonsai en Blender |
| `ARCHICAD_UNREACHABLE` | Archicad no responde en su API JSON |
| `TAPIR_MISSING` | Falta el complemento Tapir en Archicad |
| `CIVIL_UNAVAILABLE` | El dibujo no es de Civil 3D |
| `FORMAT_UNSUPPORTED` | El programa no puede agregar o importar ese formato |
| `FILE_TOO_LARGE`, `INVALID_FILE` | El archivo supera 200 MB o no es base64 válido |
| `INVALID_URL` | La dirección no es `https://` ni local |
| `UNKNOWN_ACTION`, `BAD_REQUEST`, `HOST_ERROR` | Errores genéricos |

El panel traduce cada código a un mensaje en español (`toolError` en `tool-host.ts`).

## Transportes

| Transporte | Envío desde el panel | Respuesta del programa |
| --- | --- | --- |
| WebView2 (Civil 3D, Navisworks) | `chrome.webview.postMessage(msg)` | `PostWebMessageAsJson(reply)` |
| SketchUp | `window.sketchup.lumora(JSON.stringify(msg))` | `dialog.execute_script("window.__lumoraHostReply(...)")` |
| Vínculo local (Blender, Archicad) | `POST http://127.0.0.1:<puerto>/lumora` con la cabecera `X-Lumora-Token` | Cuerpo JSON de la respuesta |

### Vínculo local

1. El programa elige un puerto libre entre 48731 y 48760 y genera un token.
2. Abre `https://<lumoranet>/tools/<programa>/#link=<puerto>&token=<token>`.
3. El panel guarda el vínculo para esa pestaña y lo borra de la barra de direcciones.
4. Cada petición pasa por la verificación previa CORS (`OPTIONS`), que responde con `Access-Control-Allow-Private-Network: true` solo para el origen configurado.
