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
scripts/package.py     Genera los instaladores de Blender, SketchUp y Archicad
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

### Blender 0.55 · Bombas, transitorios, bajantes y planos

Abre **N → Lumora** en Modo Objeto. Los cálculos trabajan sobre las tuberías vinculadas mediante el flujo de plantas CAD. Para una red a presión define primero los diámetros interiores, la alimentación y las demandas de diseño. Para saneamiento define los aportes simultáneos y una descarga. Comprueba siempre los puertos abiertos y los avisos antes de usar los resultados.

* **Bomba en línea.** Selecciona un tramo recto y usa **Generar piezas MEP → Bomba en línea**. Se conserva la posición de los extremos, incluidas sus condiciones. Selecciona el nuevo IfcPump y configura **Curva de la bomba**. La curva a velocidad fija es H = H₀ − (H₀ − Hn)(Q/Qn)², con caudal nominal en L/s, alturas en m y rendimiento constante en %. Se calcula la potencia absorbida estimada a partir del caudal impuesto por la demanda. Usa K = 0 si la curva ya incluye la pérdida de la bomba. Comprueba el sentido. Una bomba en un lazo, un flujo inverso o una altura calculada no positiva impiden calcular la red.
* **Transitorio hidráulico.** Elige un tramo recto resuelto sin derivaciones intermedias. Ajusta celeridad según material y fluido, tiempo de maniobra, duración y límite de presión manométrica. El cierre reduce linealmente la velocidad de salida hasta cero con carga de entrada constante. La parada retira la altura indicada en la entrada con carga de salida constante. El método de las características usa Courant 1 y fricción de Darcy cuasiestacionaria para agua a 20 °C. El panel muestra extremos y el editor de texto de Blender guarda la serie temporal CSV. Un cambio de datos hidráulicos invalida el resumen. Son escenarios de tramo único. No se simulan la dinámica del rotor, válvulas de retención, aire, cavitación ni reflexiones en toda la red. Una depresión requiere estudiar la presión absoluta y de vapor del sitio.
* **Bajantes sanitarias.** En **Datos hidráulicos → Sanitaria por gravedad** indica el diámetro interior actual, la fracción de área de agua y el diámetro exterior mínimo. Para tramos verticales descendentes ventilados se acumula el caudal de diseño. Se estima la capacidad anular con Wyly–Eaton, Q en galones estadounidenses por minuto = 27,8 × fracción^(5/3) × diámetro interior en pulgadas^(8/3). Se propone el primer exterior de la serie orientativa de PVC en `cad_design.py` que satisface el caudal y mínimo indicados. **Dimensionar bajantes seleccionadas** muestra la propuesta y actualiza la geometría y el diámetro interior al confirmar. Solo se reconstruyen rectas intactas. Revisa ventilación, aportes simultáneos, reducciones, continuidad de diámetros, ficha del proveedor y normativa local. Los ramales con pendiente siguen usando Manning. Estas herramientas son de predimensionamiento.
* **Planos.** En **Crear o actualizar plano BIM** da un nombre, eje de corte y cota en metros. Z genera una planta, X e Y generan secciones. Reutiliza el nombre para sustituir el corte. Guarda el .blend para conservar las definiciones. Usa **SVG** para guardar una copia vectorial. Al exportar o subir el modelo actual como GLB se recalculan las intersecciones de las mallas visibles, con hasta 20 cortes y 100 000 segmentos en conjunto. En LumoraCloud guarda el GLB en BIM y ábrelo en **Modelos BIM → Planos**. Selecciona una línea o elemento, mide dos puntos y vuelve a 3D. La medida está en el plano del corte. Los planos son instantáneas de la geometría al exportar. Para refrescarlos vuelve a publicar el GLB completo. La exportación de familias omite esos planos.
* **Revit 2027.** Con ambos complementos instalados en la misma PC, pulsa **Copiar código · Revit / AutoCAD** y usa en Revit **Lumora → Enviar a Blender** o **Recibir de Blender**. Puedes intercambiar la selección o el modelo visible. Se comparten mallas evaluadas en coordenadas internas y escala métrica. El modo de malla crea o actualiza DirectShape de Lumora por identificador. A partir de 0.56 se puede elegir la reconstrucción nativa. Cada envío a Blender crea una colección independiente. Cierra el vínculo cuando termines. El código es temporal y da acceso al vínculo local.

Comprueba los recorridos anteriores con `blender -b --factory-startup --python-exit-code 1 --python tests/check_blender_pump_sheets.py`.

### Blender 0.56 · Transitorios de red y Revit nativo

1. Valida una red conectada de agua a presión con una alimentación y demandas positivas. Comprueba los diámetros interiores, rugosidad, coeficientes K, sentido de cada bomba y curva a velocidad nominal. Los extremos sin consumo deben estar cerrados. Se admiten derivaciones, accesorios en línea, tes y circuitos cerrados. No se cruzan redes desconectadas.
2. Selecciona la válvula que se cerrará, la bomba que se detendrá o la tubería cuya salida con demanda se cerrará. Abre **N → Lumora → Transitorio · red completa**. Para maniobras combinadas selecciona las bombas y válvulas de la misma red y activa **Accionar todas las bombas y válvulas seleccionadas**. Especifica los tiempos de inicio y duración de cierre y parada por separado. El resto de equipos sigue interviniendo en la propagación.
3. Indica la celeridad común del sistema en m/s, la duración total y el límite superior de presión manométrica. Usa valores del proyecto. Se calculan extremos, instantes y caudal máximo absoluto de cada pieza. Consulta el panel de la pieza o actualiza el informe de Lumora. **Editor de texto → Red …csv** contiene una serie con presión en los extremos A y B, mínimos y máximos espaciales y caudales con signo de cada tramo en L/s. Los índices identifican subtramos entre tomas. Los caudales positivos siguen el eje A → B. La tabla temporal puede estar muestreada, pero los extremos se calculan en todos los pasos. Los cambios en cualquier parte del circuito invalidan los resúmenes anteriores. El CSV queda como instantánea.
4. El modelo usa el método de las características 1D con paso común, número de Courant máximo 1 y fricción Darcy cuasiestacionaria. La presión de suministro es fija. Cada demanda funciona como un orificio calibrado con el estado inicial. El cierre reduce el área linealmente y la parada reduce la velocidad de giro según una rampa. Se aplican leyes de afinidad, curva parabólica y retención ideal. Las tes equilibran los caudales y las pérdidas locales por brazo. Se requieren tramos de tubería entre equipos y demandas fuera de sus puertos. Si el paso necesario excede el presupuesto de cálculo se pide reducir la duración o revisar los tramos cortos.
5. Es una simulación preliminar de agua monofásica. Comprueba la sensibilidad a la celeridad y a los tiempos de maniobra. Si aparece depresión, revisa la presión absoluta, presión de vapor y protecciones antes de usar los resultados. No incluye separación de columna, aire, inercia real del motor ni curvas de cuatro cuadrantes. **Transitorio · tramo aislado** mantiene el cálculo independiente anterior.

Para crear elementos editables copia el código y, en Revit 2027, abre **Lumora → Recibir de Blender**. Elige selección o modelo visible. Revisa el recuento y selecciona nativos y familias con respaldo de malla, solo editables o mallas. Envía juntas las tuberías y sus codos, tes y reducciones. Las familias generadas requieren una plantilla de modelo genérico sin anfitrión. Se conservan las ediciones de los nativos ya importados. Consulta el README de LumoraRevitAPI para ver los tipos, sistemas, parámetros y límites.

Prueba con `blender -b --factory-startup --python-exit-code 1 --python tests/check_blender_network_surge.py`.
