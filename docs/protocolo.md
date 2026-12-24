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
| `export` | `format` (`skp`, `ifc`, `glb`, `landxml`, `nwd`); en Blender, `selected: true` con `glb` exporta solo la selección (familias de Interiorismo; `NOTHING_SELECTED` si no hay nada) | `{ name, mime, base64 }` |
| `append` (Navisworks) | `name`, `base64` | `{ message }`: agrega el modelo de Lumora al documento abierto |
| `import` (Blender) | `name`, `base64` | `{ message }`: importa IFC (Bonsai), GLB/glTF, FBX u OBJ en la escena |
| `openUrl` | `url` (`https://` o local) | `true` |
| `interiorScene` (Blender) | `name`, `glb` (base64), `camera`, `light`, `sky`, `settings` | `{ message }`: arma la escena de Interiorismo (colección «Lumora», sol, cielo Nishita, luces y cámara) |
| `interiorRender` (Blender) | Igual que `interiorScene` | `{ name, mime, base64, width, height, seconds }`: PNG renderizado con Cycles o EEVEE |
| `runScript` (Blender) | `script`, `title?` | `{ message, output }`: solo con «Permitir scripts de Interiorismo» activado; el script se vuelve a validar |

### Interiorismo en Blender

El visor de Lumora usa three.js (Y arriba, −Z norte, +X este, metros). El complemento convierte cada
vector `(x, y, z)` a Blender como `(x, −z, y)`:

- `camera`: `{ position, target, fov }` con `fov` vertical en grados.
- `light`: `{ sun: { direction, intensity, color }, environment, exposure, sky, background, lamps: [{ kind, position, target, color, intensity }] }`;
  `direction` apunta hacia el sol y `intensity` de las lámparas está en candelas (se convierten a vatios).
- `sky`: `{ azimuth, altitude, turbidity, preset, background }` del lugar, fecha y hora del proyecto.
- `settings`: `{ engine: "CYCLES" | "BLENDER_EEVEE_NEXT", samples, width, height, denoise, exposure }`;
  la exposición lineal de three.js se pasa a pasos (`log2`).

Interiorismo se abre vinculado desde el botón «Abrir Interiorismo» del panel (o pegando el código
`puerto:clave` que copia «Copiar código»).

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
| `SCRIPTS_DISABLED` | Los scripts de Interiorismo están desactivados en las preferencias del complemento |
| `SCRIPT_BLOCKED` | El script usa módulos o funciones no permitidos |
| `RENDER_FAILED` | Blender no produjo la imagen |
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

### Intercambio con Revit

El cliente de escritorio usa el mismo POST local autenticado. `lumora.blender.revitPush` añade al mensaje los campos `format: "lumora-mesh/1"`, `units: "m"` y `elements`. Devuelve `count` y `collection`. `lumora.blender.revitPull` exige `selected` booleano y devuelve el mismo formato de mallas. Cada elemento contiene id, name, category (IFC), level, color RGB de 8 bits, properties de texto, vertices XYZ en metros y faces como tripletas de índices desde cero. Límites por intercambio de 5 000 elementos, 300 000 vértices, 500 000 triángulos y 48 MiB en el cliente. Envía selecciones más pequeñas para modelos grandes.

### Planos dentro de GLB

`asset.extras.lumoraSheets` contiene `version: 1`, `units: "m"` y `sheets`. Cada plano tiene name, axis, at y lines. Las líneas se agrupan por node (índice original de nodo glTF) con segments de cuatro números [u1,v1,u2,v2]. Los ejes del corte en coordenadas de Blender son XY para Z, YZ para X y XZ para Y. Los planos se almacenan con los permisos y la versión del propio GLB.

#### Descriptores opcionales de Blender 0.56

El resultado de revitPull mantiene los triángulos de respaldo. Para tuberías y ductos rectos se añade section con start y end en metros internos, width y height. Un conducto circular usa height igual a cero. En equipos de revolución, profile contiene pares de distancia longitudinal y radio en metros. Para accesorios se añade fitting con kind igual a TEE, BEND o REDUCER y ports con las coordenadas mundiales en metros. La tercera toma de TEE es el ramal. El receptor usa solo extremos inequívocos de curvas recién importadas.

El informe de cadRefresh incluye surgeMin y surgeMax en bar, surgeLowAt y surgeHighAt en segundos y surgePeak en L/s para las piezas simuladas. Las series CSV permanecen en el archivo de Blender.

#### Conexiones MEP y cavidades de vapor en Blender 0.57

En bombas y válvulas, los extremos de `section.profile` dan el radio de cada toma. `section.reverse` es opcional y vale falso por defecto. Si es verdadero la aspiración de la bomba está en `end`. El resumen de clasificación CAD puede incluir `minPortSpanM`, separación mínima tridimensional en metros del grupo de bloques de dos tomas. Las coordenadas se mantienen fuera de la solicitud de IA.

En `cadRefresh`, `sourceCount` cuenta las cargas fijas, `atmosphere` y `vaporPressure` están en kPa absolutos y `vaporBar` en bar manométricos. `vaporPeakL` y `vaporEndL` son litros de vapor por pieza. `vaporStart`, `vaporPeakAt` y `lastCollapseAt` están en segundos y se omiten si el evento no ocurrió. `collapses` cuenta cierres locales y `voidFraction` es el máximo cociente de volumen de cavidad a volumen de celda. El CSV añade `vapor_L` y `colapsos_acum` por tramo sin mover las primeras nueve columnas.

#### Ficha técnica y protecciones · 0.58

`technicalRead` recibe `active` y devuelve clases, identificador de sesión del objeto, fabricante detectado, ficha y resultados hidráulicos. `technicalApply` recibe `target` y `sheet` con `discipline, category, spec, parts, notes, results`. La ficha sigue BudgetSpecification, con resultados WorkQualityResult por id de control. Un destino vacío crea una pieza. El enlace exige que la malla seleccionada y su clase coincidan para editar. Las solicitudes usan el mismo token local de Blender.

`cadRefresh` añade `protection` a la fila del tramo de control. En `revitPull` el campo `section.protection.kind` es TANK, RELIEF o AIR. Volumen en litros, presiones manométricas en bar, DN de salida de aire en mm. El diámetro del conector está en `section.width` en metros. `section.branchOf` referencia el identificador de la tubería principal de la transferencia.

#### Resumen estructural · 0.59

El cálculo se ejecuta en Blender. Se guardan las entradas y resultados completos en el .blend. Los operadores locales lumora.struct_seismic, lumora.struct_member y lumora.struct_report o lumora.struct_html procesan el edificio, las piezas y las memorias respectivamente. La memoria de escena rechaza resultados locales desactualizados. El índice interno de zona va de 0 a 5 para I a VI.

En technicalRead, structure contiene las propiedades LM.Struct.* vigentes, un estado STALE si se debe recalcular o un objeto vacío. PRELIMINARY indica un cálculo inicial, REVIEW identifica problemas de sección y Review contiene los avisos. Ningún estado acredita cumplimiento. Se transmiten los resúmenes al IFC, GLB de modelo y Revit. Al intercambio de ficha con IA solo se añade el estado. Las cargas, resultados numéricos y registros de control no se adjuntan al mensaje. El usuario controla los textos y campos libres que decide compartir.

### Blender 0.60 · Pórticos

Las tres acciones usan el vínculo local de Blender y requieren product igual a ETABS o SAP2000. Los mensajes llevan el prefijo lumora.blender.

- **csiInspect** devuelve product, api (REGISTERED, NOT_FOUND o NOT_WINDOWS) y frame (revision, nodes, bars y warnings, o null si falta calcular). Solo comprueba el registro local de la API.
- **csiPackage** requiere revision vigente. Devuelve un ToolFile con el archivo indicado en format (ifc, html o zip). La revisión se vuelve a comprobar contra la escena.
- **csiCompare** requiere revision y json, el texto de resultados del producto indicado. Guarda únicamente la comparación validada en la escena y devuelve summary. El usuario guarda el .blend por separado.

Estas acciones no aceptan rutas, ejecutables ni claves de CSI. Consulta [Pórtico espacial](portico.md).

### Blender 0.61 · Armado y expedientes

Para un pórtico calculado, `csiInspect` devuelve además `frame.detailRevision` y `frame.hosts` o `frame.steelError` cuando debe reajustarse el acero. En `csiPackage` enviar `format=municipal`, `product`, `revision`, `detailRevision`, `delivery` (OPEN_BIM o TRADITIONAL), `project`, `author` y `profile`. La respuesta es un ZIP en el formato habitual. El flujo es local e independiente del licenciamiento CSI. El perfil tiene esquema `lumora-municipio/1`, cuatro campos de texto (municipality, procedure, edition, source) y listas common, openBim y traditional. Se validan formato y revisiones sin leer rutas de archivos recibidas por el vínculo.
