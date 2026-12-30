# Comparación estructural en 3D · 0.252

## Flujo de trabajo

1. Abre **Lumora → Estructuras → Pórtico** en Blender. Revisa apoyos, ejes locales, secciones, brazos rígidos, liberaciones, cargas y diafragmas. Calcula el pórtico y ajusta **Tolerancias de comparación**. Los valores se guardan con la escena del proyecto en el archivo `.blend`.
2. Exporta el paquete ZIP del pórtico. Trabaja con una sola revisión. Revisa las instrucciones incluidas y ejecuta los dos análisis en carpetas separadas. Para ETABS usa `python frame_csi.py ETABS --resolver` en Windows con licencia, API local, comtypes y NumPy. Para OpenSeesPy usa `python frame_opensees.py` con OpenSeesPy y NumPy. El conector de CSI crea un modelo nuevo. No lee automáticamente el modelo que esté abierto en ETABS.
3. Usa **Comparar resultados externos** en Blender o los controles de ETABS y OpenSees de Lumora con el vínculo de Blender activo. Importa un JSON de resultados por motor, en cualquier orden. Cada importación sustituye los resultados anteriores del mismo motor y recalcula todos los pares disponibles. Guarda el `.blend` para conservar los resultados.
4. Cuando hay excesos se muestra la combinación y el par con la mayor diferencia relativa al margen. Para revisar otros, elige combinación, par y tipo de resultado en **Diferencias por combinación · 3D**. En Lumora elige la combinación y usa **Resaltar en Blender** en la fila del par. La vista indica qué selección está dibujada hasta que apliques otra.
5. **Enfocar mayor** centra la vista 3D de Blender en el exceso más alto de esa selección. Usa el modo Objeto y sal de la cámara para centrar la vista. **Ocultar diferencias** retira las marcas temporales. Se preservan geometría, materiales y selección del modelo.
6. Si cambian los márgenes, usa **Reevaluar tolerancias** para actualizar todos los pares con los datos guardados. Si cambia el modelo analítico se requiere un cálculo de la revisión vigente. El vínculo rechaza peticiones de una evaluación anterior. Vuelve a consultar el vínculo si hiciste cambios desde Blender.

## Interpretación

| Marca en Blender | Resultado comparado |
| --- | --- |
| Aro rojo | Fuerzas y momentos de reacción en el apoyo |
| Cruz rosa | Traslaciones y giros del nudo |
| Barra y punto naranja | Axil, cortantes, torsión y momentos en inicio, centro o final de la barra |
| Superficie o punto naranja | Resultantes de lámina o acciones en la interfaz de una membrana |

Cada componente se compara con su signo en los mismos ejes, estación y unidades. El desvío es **B − A**. Se marca cuando **|B − A| > margen absoluto + porcentaje / 100 × máx(|A|, |B|)**. Por ejemplo, con 1 % y 0,01 kN, comparar 100 kN y 102 kN da 2 kN frente a un límite de 1,03 kN. El límite se ajusta por magnitud en mm, mrad, kN, kN·m, kN/m y kN·m/m. El detalle numérico identifica la unidad de salida, incluida la conversión a m o rad.

Un componente fuera de margen cuenta una vez por par y combinación. Dos componentes fuera en la misma sección producen una sola marca. Si falta un caso activo, ese resultado queda pendiente para los pares afectados. Un cero informado sí es un dato. El informe HTML filtra por combinación, par, magnitud y estado. En el ZIP, `diseno.csv` contiene el detalle de diseño y `comparacion.csv` los casos básicos y servicio.

## Alcance de la revisión

La comparación reconstruye combinaciones lineales de primer orden a partir de los casos básicos con los factores del pórtico. Incluye servicio D+L cuando ambas cargas están activas. Las envolventes, los cálculos no lineales y la superposición modal requieren un tratamiento independiente. En las membranas con subestructura común, las acciones se recuperan a partir de desplazamientos y rigidez compartida. La coincidencia entre motores tampoco valida por sí sola las hipótesis de partida ni el cumplimiento normativo.

Las pruebas incluyen pórticos y láminas con OpenSeesPy, diferencias controladas en datos de formato ETABS, casos ausentes y cambios de tolerancia. Queda validar con la versión licenciada de ETABS del proyecto y un edificio real.
