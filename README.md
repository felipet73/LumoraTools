# LumoraTools

Herramientas que conectan programas de diseño y planificación con **LumoraNet**. Las paletas y los vínculos usan la interfaz web de Lumora (`/tools/<programa>/` en LumoraFrontEnd), con la misma sesión, contexto, proyecto y Archivos. Los paquetes Dynamo ofrecen nodos C# y se conectan a flujos INBOUND de Lumora mediante perfiles del entorno, sin guardar credenciales en los gráficos.

| Programa | Cómo se conecta | Carpeta | Qué hace hoy |
| --- | --- | --- | --- |
| **Power BI y automatizaciones** | Conector Power Query, puente de eventos y adaptadores | [`integrations/`](integrations/README.md) | Genera un reporte de actividad; conecta UiPath, Power Automate y n8n, y recopila HTML público configurable |
| **LumoraDynRvt** | Nodos Zero-Touch en Dynamo para Revit **2027** | [`dynamo/`](dynamo/README.md) | Lee elementos y parámetros, prepara tablas y las envía a automatizaciones de Lumora |
| **LumoraDynCivil** | Nodos Zero-Touch en Dynamo para Civil 3D **2027** | [`dynamo/`](dynamo/README.md) | Consulta alineamientos, PK, superficies y cantidades; prepara y envía datos a Lumora |
| SketchUp | Panel **dentro** del programa (`UI::HtmlDialog`, Ruby) | [`sketchup/`](sketchup/README.md) | Cuantifica componentes, áreas por material o etiqueta y volúmenes; exporta SKP o IFC (Pro) a Archivos |
| Civil 3D | Panel **dentro** del programa (paleta WebView2, .NET) | [`civil3d/`](civil3d/README.md) | Lee alineamientos, superficies y corte y relleno; exporta LandXML a Archivos |
| Navisworks | Panel **dentro** del programa (panel acoplable WebView2, .NET Framework 4.8) | [`navisworks/`](navisworks/README.md) | Agrega modelos de Lumora (IFC de Blender, RVT, DWG) al modelo federado, cuantifica por modelo y categoría y guarda el NWD en Archivos |
| Blender + Bonsai | **Vínculo** local, panel integrado con WebView2 en Windows x64 | [`blender/`](blender/README.md) | Abre LumoraNet e Interiorismo, crea IFC 4 con IfcOpenShell o Bonsai, cuantifica por clase IFC y exporta GLB; importa modelos de Lumora (IFC, GLB, FBX, OBJ) |
| Archicad | **Vínculo** local (API JSON y Tapir) | [`archicad/`](archicad/README.md) | Cuenta elementos por tipo, lee propiedades y publica IFC a Archivos |
| Primavera P6 | **Conversión** en el panel (XER), sin complemento | [`primavera/`](primavera/README.md) | Importa XER a Gestión de Proyectos y exporta cronogramas de Lumora como XER |

## Modelos en todos los paneles

Cada panel (Revit, AutoCAD, Excel, Project y estas herramientas) tiene la sección **Modelos**: lista los modelos de Archivos del contexto y los abre con el visor adecuado:

- **ThatOpen** para IFC (por ejemplo, el que creas en Blender con Bonsai);
- **glTF** (three.js) para los GLB exportados desde Blender;
- **Autodesk** para RVT, DWG, NWD, NWC, FBX, STEP e IFC, con la cuenta de Autodesk conectada en Lumora BIM.

Desde ahí el modelo se puede descargar, abrir en Lumora BIM o enviar al programa: **Agregar a Navisworks** o **Importar en Blender**. Al guardar un modelo exportado desde Blender, el panel salta a Modelos y lo muestra.

Más detalle en [docs/arquitectura.md](docs/arquitectura.md) (por qué cada programa usa esa forma) y [docs/protocolo.md](docs/protocolo.md) (mensajes entre el panel y el programa).

## Estructura

```
dynamo/               LumoraDynRvt + LumoraDynCivil: nodos 2027, transporte común, ejemplos y paquetes
integrations/         Power BI, UiPath, Power Automate, n8n y extracción HTML
link/lumora_link/      Vínculo local en Python (Blender y Archicad): HTTP en 127.0.0.1, token, CORS
blender/lumora_blender Complemento de Blender (panel N › Lumora) + ifc_builder.py
archicad/              Programa acompañante para la API JSON de Archicad
sketchup/              Extensión de SketchUp (.rbz)
civil3d/               Complemento .NET de Civil 3D (núcleo con pruebas + paleta WebView2)
navisworks/            Complemento .NET Framework de Navisworks (núcleo con pruebas + panel WebView2)
primavera/             Documentación del intercambio XER (la conversión vive en LumoraFrontEnd)
scripts/package.py     Genera dist/lumora_blender.zip, dist/lumora_sketchup.rbz, dist/lumora_archicad.zip
tests/                 Pruebas de Python y Ruby
```

## Desarrollo

```bash
python scripts/package.py
```

```bash
pip install ifcopenshell
```

```bash
python -m unittest discover -s tests -v
```

```bash
ruby tests/test_sketchup_bridge.rb
```

```bash
dotnet test civil3d/tests/Lumora.Civil3D.Tests
```

```bash
dotnet test navisworks/tests/Lumora.Navisworks.Tests
```

El panel web se sirve en desarrollo con `corepack pnpm --filter @lumora/lumoranet-tools dev` (LumoraFrontEnd, puerto 4305). Para que los complementos apunten a otro servidor, define `LUMORA_WEB_URL` o configura la dirección en cada programa.


## Dynamo 2027

```powershell
dotnet test dynamo/tests/Lumora.Dynamo.Tests -c Release
python scripts/package_dynamo.py --build
```

Genera `dist/LumoraDynRvt-0.1.0.zip` y `dist/LumoraDynCivil-0.1.0.zip`. Consulta [instalación, nodos, conexión y límites](dynamo/README.md). Son paquetes iniciales de lectura y envío explícito a automatizaciones; la ejecución dentro de cada anfitrión requiere la comprobación manual indicada en esa guía.
