# Lumora para Civil 3D

[IFC vial · Presupuestos, Planificación y Planillas](../docs/medicion-vial-ifc.md)

[Franjas de rodadura y extremos · 0.246](../docs/verificacion-puente.md) · Recalcular la comparación con OpenSees. La lectura de tensiones 0.242 quedó sustituida.

[Submodelo jerárquico Q9 · 0.241](../docs/submodelo-q9.md) · Detalle de cortes, equilibrio local y contraste de mallas con los ejes finales.

[Refinamiento por errores de torsión y fatiga · 0.240](../docs/refinamiento-dirigido.md) · Cortes pendientes, paneles intervenidos y nuevas posiciones de ejes móviles.

[Lámina Q9 y puntos de Gauss · 0.239](../docs/lamina-q9.md) · Torsión y rangos de fatiga por vano con integración 3×3 y control de malla.

[Cortes físicos de la unión · 0.238](../docs/cortes-union.md) · Acoplamiento sobre el ancho del alma y recuperación de esfuerzos y rangos en cinco cortes por viga y vano.

[Uniones losa–viga · 0.237](../docs/lamina-local.md) · Matrices dispersas, refinamiento local independiente y recuperación equilibrada para comparar esfuerzos y fatiga.

[Apoyo parcial y barrido vehicular · 0.236](../docs/apoyo-parcial.md) · Contacto sin tracción, refinamiento por bordes y verificación conjunta.

[Contacto y refinamiento adaptativo · 0.235](../docs/contacto-tablero.md) · Huellas de neumáticos, placas de apoyo y convergencia por alternativa.

[Tablero de lámina · 0.234](../docs/tablero-lamina.md) · Continuidad, radio, esviaje, fatiga y redimensionamiento de apoyos y cimentaciones.

[Parrilla espacial de puentes · 0.233](../docs/puente-espacial.md) · Cargas móviles, torsión, espectro multimodal CQC y redimensionamiento de vigas y cabezales.

[Estructura de puentes · 0.232](../docs/estructura-puente.md) · Anteproyecto de hormigón armado con trenes móviles, interacción suelo–estructura y ejes de barras en Blender y Civil 3D.

[Estribos y cimentaciones · 0.231](../docs/cimentaciones-puente.md) · Predimensionamiento de estribos, encepados, pilotes perforados, enrocado y filtro. Pendientes el estudio geotécnico por apoyo, las verificaciones estructurales y sísmicas y el ensayo en DWG real.

[Puentes · 0.230](../docs/puentes-acoplados.md) · Comparación de luces y pilas, socavación preliminar, transporte de fondo y retorno del cauce a las alcantarillas. Pendientes la calibración de campo, la verificación de estribos y la validación normativa del proyecto.

[Cauces 2D · 0.229](../docs/cauces-2d.md) · Envolvente de diseño por período, obstrucción por cruce y recálculo hidráulico del puente en Blender y Civil 3D.

[Red de drenaje · 0.228](../docs/drenaje-integral.md) · Cunetas, bajantes, disipación, enrocado y simulación de desbordes sobre el terreno.

[Hidrología vial · 0.227](../docs/hidrologia-vial.md) · Cuencas en TIN, IDF, control de alcantarillas, socavación y obras físicas de anteproyecto.

[Obras viales · 0.226](../docs/obras-transversales.md) · Alcantarillas, muros y estabilización por alternativa. Guías 3D de anteproyecto y costos por tramo.

[Planta y rasante · 0.225](../docs/proyecto-vial.md) · LUMORAPREDIOS, costos por tramo, drenaje, estabilidad e interferencias. Pendiente validación con DWG real.

[Alineamiento alternativo · 0.224](../docs/eje-articulado.md) · LUMORARASANTE crea tangentes y clotoides nativas en un eje independiente.

[Bordes y objetivos · 0.223](../docs/clotoides.md) · LUMORARASANTE permite asignar la propuesta y verificar el corredor reconstruido.

[Peraltes · 0.222](../docs/peraltes.md) · LUMORARASANTE crea perfiles de borde y eje al confirmar la propuesta.

[Visuales desde Blender · 0.221](../docs/visibilidad-3d.md) · LUMORAVISIBILIDAD muestra las líneas temporales en el dibujo.

[Criterios NEVI-12 · 0.220](../docs/rasante-nevi.md) · Perfil alternativo con parábolas verticales.

[Rasante alternativa · 0.219](../docs/rasante.md) · LUMORARASANTE crea un perfil de diseño para revisión.

[Diagrama de masas · 0.218](../docs/diagrama-masas.md) · LUMORAMASAS inserta el gráfico desde JSON.

[Próximos intercambios de terreno, obra lineal y redes con Revit, Blender y Lumora](../docs/plan-addins.md)

Complemento .NET para Civil 3D 2027 (AutoCAD R26, .NET 10). Abre el panel de LumoraNet en una **paleta WebView2** y lee el modelo de obra civil.

## Materiales · 0.217

**LUMORAOBRALINEAL** exporta el área transversal de las formas por código de material en cada ensamblaje aplicado. [Preparar las formas y comparar las mediciones](../docs/materiales-corredor.md).

## Corredores · 0.216

**LUMORAOBRALINEAL** incluye las secciones calculadas de cada región con códigos Top y Datum. [Preparación, medición en Blender y límites de cobertura](../docs/secciones-corredores.md).

## Obra lineal · 0.215

**LUMORAOBRALINEAL** guarda el LandXML en disco. La paleta usa el mismo escritor para enviar a Archivos. Se incorporan perfiles evaluados por progresiva, líneas características principales de corredores y piezas de redes. [Ejemplo de dos revisiones, límites y verificación en Blender](../docs/obra-lineal.md).

## Proyectos

| Proyecto | Contenido |
| --- | --- |
| `src/Lumora.Civil3D.Core` | Protocolo de mensajes, tablas de cantidades y escritura de LandXML 1.2. No depende de Autodesk y tiene pruebas. |
| `src/Lumora.Civil3D` | Comandos, cinta "Lumora Civil", paleta WebView2 y lectura de alineamientos y superficies. |
| `tests/Lumora.Civil3D.Tests` | Pruebas xUnit del núcleo. |
| `bundle/Lumora.Civil3D.bundle` | Manifiesto del paquete para la carga automática (`ApplicationPlugins`). |

La API de Civil (`AeccDbMgd`) no está publicada en NuGet, así que el complemento la usa **por reflexión** en tiempo de ejecución. Si un miembro no existe en una versión de Civil, ese dato queda vacío en lugar de fallar.

## Compilar e instalar

```bash
dotnet build civil3d/src/Lumora.Civil3D/Lumora.Civil3D.csproj -c Release
```

1. Copia `bundle/Lumora.Civil3D.bundle` a `%APPDATA%\Autodesk\ApplicationPlugins\`.
2. Copia la salida de `bin/Release/net10.0-windows/` en su carpeta `Contents/Windows/`.
3. Define `LUMORA_WEB_URL` con la URL de LumoraNet. Si no la defines, usa `http://127.0.0.1:4305/tools/civil3d/`.

## Uso

- Comando `LUMORACIVIL` o la pestaña **Lumora Civil › Abrir Lumora**.
- `LUMORACIVILRECARGAR` recarga el panel.

Los comandos tienen nombres distintos a los del complemento de AutoCAD (`LUMORA`), así que los dos pueden cargarse a la vez.

## Desde el panel

- **Cantidades:**
  - alineamientos: longitud, PK inicial y final, perfiles;
  - superficies: puntos, área 2D y 3D, cotas;
  - superficies de volumen: corte, relleno y neto.
- **Enviar modelo:** genera un LandXML 1.2 con las superficies TIN (puntos y caras) y los alineamientos (muestreados como polilínea por PK) y lo guarda en Archivos del proyecto.

## Coordinación con Blender 0.191

El LandXML incluye el identificador del dibujo y el de cada superficie. Las estaciones, cotas y dimensiones se convierten según las unidades del dibujo. Los pies internacionales conservan su unidad. En el resto de unidades admitidas la salida es métrica. Una superficie con vértices incompletos o más de 250.000 triángulos requiere corrección o división antes de exportar. [Piloto y límites](../docs/coordinar-terreno.md).
