# Arquitectura de LumoraTools

## El objetivo: una sola interfaz

Cada programa abre **la misma aplicación web de Lumora**: `apps/lumoranet-tools` en LumoraFrontEnd, publicada en `/tools/<programa>/`. Así cada herramienta tiene sin trabajo extra:

- el inicio de sesión de LumoraNet (correo o redes) y el contexto y proyecto activos;
- las aplicaciones de Lumora (Proyectos, Gestión de proyectos, Presupuestos, Archivos, BIM…);
- la subida a **Archivos** con la sesión del usuario y sus permisos;
- el idioma, el tema y la portada 3D con la animación de cada programa;
- las mejoras futuras: una nueva función del panel llega a todos los programas.

Lo único que cambia entre programas es el **transporte** de los mensajes entre el panel y el programa. El formato de los mensajes es el mismo en todos ([protocolo.md](protocolo.md)).

## Panel integrado o aplicación tipo vínculo

| Forma | Cuándo conviene | Programas |
| --- | --- | --- |
| **Panel integrado**: el programa muestra la web dentro de su ventana | El programa tiene un navegador embebible y una API en su propio proceso | SketchUp (`UI::HtmlDialog`), Civil 3D (paleta WebView2), Navisworks (panel acoplable WebView2), igual que AutoCAD, Revit y MS Project |
| **Vínculo local**: el panel se abre en el navegador y habla con un servidor local del programa | El programa no tiene un navegador embebido útil, o su API es externa (JSON o Python) | Blender (complemento Python con su panel nativo), Archicad (API JSON en `localhost:19723`) |
| **Conversión de archivos**: sin complemento | El programa intercambia por archivos estándar o la instalación es corporativa | Primavera P6 (XER), con la API REST de P6 EPPM como paso siguiente |

### Por qué cada programa usa esa forma

- **SketchUp:** `UI::HtmlDialog` es Chromium embebido y estable desde SketchUp 2017. El puente es la API oficial, `window.sketchup.<callback>` y `execute_script`. Es la experiencia más integrada y no necesita instalar nada más que el `.rbz`.
- **Civil 3D:** es AutoCAD con la API de Civil, así que reutiliza el patrón ya probado del complemento de AutoCAD (paleta, WebView2, `postMessage`). Lee la API de Civil por reflexión para no depender de ensamblados que no están en NuGet.
- **Navisworks:** tiene una API .NET en su propio proceso y paneles acoplables (`DockPanePlugin`), así que usa el mismo patrón que AutoCAD y Civil 3D con WebView2 para WinForms. Es el punto de coordinación: agrega los modelos que viven en Lumora (el IFC creado en Blender, RVT, DWG) al modelo federado y devuelve el NWD publicado a Archivos. Navisworks 2025–2026 cargan .NET Framework 4.8, por eso el núcleo es `netstandard2.0` y se prueba en el CI sin la API de Autodesk, que no está en NuGet.
- **Blender:** la interfaz de Blender no puede alojar una web. Lo natural es un complemento Python con un panel nativo mínimo (abrir el vínculo, crear IFC) y el panel completo de Lumora en el navegador. Además Python es el lenguaje de IfcOpenShell y Bonsai, así que la creación de IFC vive en Python (`ifc_builder.py`), con pruebas fuera de Blender.
- **Archicad:** su automatización moderna es la API JSON (y el complemento Tapir), que se usa desde un proceso externo. Un pequeño programa Python hace de vínculo sin compilar un complemento C++ para cada versión de Archicad. Si más adelante hace falta una paleta dentro de Archicad, un complemento C++ con `DGBrowser` puede cargar la misma página.
- **Primavera P6:** P6 Professional no tiene un lugar práctico donde alojar una web. El XER es el formato de intercambio universal de P6 y se convierte en el navegador (`xer.ts`), con el mismo modelo neutro de cronograma que usan Excel y MS Project. Así se reutiliza el guardado en Gestión de Proyectos, incluida la actualización conservando ids.

## Seguridad

- Los programas **nunca guardan credenciales de Lumora**. Devuelven datos y archivos (en base64) al panel, y el panel llama a la API con la sesión del usuario.
- **Panel integrado:** el programa solo responde a mensajes de la página configurada, con la comprobación de origen de WebView2 o el `HtmlDialog` cargado con esa URL.
- **Vínculo local** (`link/lumora_link`):
  - escucha solo en `127.0.0.1` y verifica la cabecera `Host`, contra el *DNS rebinding*;
  - exige un token aleatorio por sesión, que viaja en el fragmento `#` de la URL (nunca llega a un servidor), y el panel lo borra de la barra de direcciones;
  - limita los orígenes a la dirección de LumoraNet configurada, con CORS y la verificación previa de *Private Network Access* de Chrome;
  - limita el tamaño de las peticiones y solo sirve acciones `lumora.<programa>.*`;
  - nunca devuelve trazas de error, solo códigos estables.
- `openUrl` solo abre direcciones `https://` o locales.

## Cómo se añade un programa nuevo

1. Agregar el tipo en `tool-host.ts` (`ToolKind`, transporte y formatos de exportación) y su texto y animación en `ToolsHeroScene.tsx`.
2. En el programa, responder al menos `hello`, `info`, `takeoff`, `export` y `openUrl` (ver [protocolo.md](protocolo.md)).
3. Si el programa usa Python, reutilizar `lumora_link` como hacen Blender y Archicad.
