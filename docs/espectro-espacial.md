# Espectro horizontal del pórtico espacial · 0.257

## En Blender y Lumora

1. En **Lumora → Estructuras → Pórtico**, revisa masas, apoyos, niveles, ejes, rigideces y diafragmas. Activa **Sismo estático y espectral X/Y** y completa los datos del sitio. Para revisar solo los modos puedes dejar el sismo desactivado.
2. Configura **Objetivo de masa por eje (%)** entre 90 y 100. Genera el modelo, revisa la geometría y calcula. Repite estos pasos si cambias el objetivo. El cálculo conserva la revisión de cada intercambio.
3. En **Respuesta modal**, revisa los dos acumulados, el residuo, los primeros períodos y el ajuste del cortante. Elige X o Y y el número del piso desde la base. Comprueba que la cota corresponda al entrepiso que quieres estudiar.
4. Con el vínculo de Blender activo, revisa en la integración estructural de Lumora la tabla de participación y la respuesta por piso. La memoria HTML funciona también sin conexión. El ZIP incluye `modal.csv` y, cuando hay espectro, `espectro.csv`. Ambos identifican la revisión.
5. Para [contrastar con ETABS y OpenSees](respuesta-lateral.md), genera el paquete de la misma revisión. La comparación usa las masas de Blender y las flexibilidades de los motores. Las tablas espectrales muestran el cálculo local de Blender. Los resultados de las combinaciones estáticas y del armado siguen separados.

6. Para las revisiones anteriores a 0.255 vuelve a generar y calcular. Importa de nuevo el JSON de cada motor si la revisión guardada carece de resultados excéntricos. En **Derivas, modos y espectro NEC**, selecciona el par de motores y el grupo NEC. La memoria y Lumora permiten escoger el caso por nombre. El ZIP incluye la comparación en `respuesta.csv`.

## Dimensionamiento y derivas

1. En **Estructuras → Pórtico**, activa **Sismo estático y espectral X/Y**. **Dimensionar con espectro** viene activo por defecto. Genera y calcula de nuevo al abrir un modelo anterior. Si desactivas la opción podrás reproducir la evaluación estática y ver el espectro como contraste. Cada cambio de criterio requiere una nueva revisión.
2. Selecciona una barra. La tabla muestra las amplitudes sísmicas en ambos extremos. La memoria interactiva y `envolventes.csv` añaden el centro del tramo. Los valores son locales en kN y kN·m, sin gravedad. El diseño calcula sus propios cortes.
3. En **Redimensionar**, ajusta el incremento y el aumento acumulado por sección en milímetros, la selección y las iteraciones. **Corregir derivas NEC** permite estudiar la rigidez antes de modelar las jaulas. Revisa la propuesta y sus avisos. Confirma para editar las mallas y recalcular o descarta para conservar la escena. El historial aplicado queda en el archivo al guardar. La memoria y el vínculo de Lumora muestran la deriva previa y posterior.
4. Para revisar resistencia, completa las jaulas. **Calcular propuesta** usa las combinaciones ampliadas en vigas, columnas y nudos. Para un muro continuo macizo usa **Hormigón armado → Muros de corte** y verifica las condiciones de cimentación. Los resultados de comprobaciones pendientes permanecen abiertos.
5. Después de modificar secciones, vuelve a exportar al motor externo. Compara exclusivamente revisiones coincidentes. La comparación con ETABS y OpenSees por flexibilidad sigue utilizando sus propios datos por piso. La nueva tabla de esfuerzos de dimensionamiento se calcula en Blender.

### Hipótesis de la búsqueda

- Se evalúa el máximo de la deriva estática media y las derivas espectrales de borde por nivel y eje. El límite inelástico del 2 % procede de la tabla 7 de NEC-SE-DS para los sistemas considerados. La verificación de resistencia usa los controles implementados de NEC-SE-HM y ACI 318S-14.
- Cada ensayo reconstruye el modelo y calcula pesos, rigideces, modos, excentricidad, factores de segundo orden y demandas. Se prueba aumentar columnas centradas, espesor de muros, vigas conservando su cara superior y combinaciones de esos grupos. Se respeta la selección y se conservan fijas las mallas vinculadas, con modificadores o bloqueadas. Si el cambio necesita otra pieza de apoyo, incluye también esa pieza en la selección.
- Entre los candidatos que mejoran los controles se prioriza alcanzar el límite y después reducir el volumen geométrico de los prismas. Si ninguno alcanza el límite se busca la menor deriva máxima. Se comprueban conectividad, estabilidad, conservación de controles y aparición de fallos. No se garantiza un óptimo global. El control de áreas disponibles, interferencias con instalaciones, apoyos y cimentaciones requiere revisión específica.
- El flujo de corrección cubre el pórtico de barras y muros rectangulares macizos. Se conservan aparte los modelos locales de membrana, vanos y mallas refinadas. Verifica su respuesta y el armado local con un análisis específico.

### Esfuerzos para diseño

Se aplican las fuerzas de inercia con signo a la estructura original, por modo y para cada excentricidad final X± e Y±. Se reutiliza la factorización o la flexibilidad completa. Se recuperan las acciones locales de las barras y se aplica una sola vez el ajuste del cortante basal. Se usa el mayor amplificador de estabilidad por escenario, con Qi de NEC-SE-DS §6.3.8 y el índice con carga factorizada de ACI §6.6.4. Si fallan la cobertura modal o la estabilidad, el dimensionamiento espectral queda pendiente.

La combinación CQC conserva las covarianzas Vz–My y Vy–Mz. La inercia se concentra en los nudos. Para un corte a distancia x, My = My₀ + x Vz y Mz = Mz₀ − x Vy. Se envuelven los dos signos de desplazamiento de masa y se forma la raíz de la suma de cuadrados de X e Y por componente. En muros se combina el salto modal de cortante en cada planta antes de tomar máximos.

Se mantienen las combinaciones originales y se agregan las familias 5 y 7 con la misma gravedad y demanda sísmica espectral en lugar del sismo estático. Las ocho esquinas de P, My y Mz dan cotas conservadoras para la interacción. Sus signos no representan una historia física simultánea. En vigas se comprueban las caras de apoyo y la flexión interior. Se acotan por separado los extremos gravitatorios y espectrales en ocho subintervalos de cada tramo libre. La norma de un momento modal lineal es convexa, por lo que su máximo en cada subintervalo se alcanza en un extremo. Se requiere revisar torsión resistente, flexión lateral, interacción cortante-torsión, ductilidad y detallado constructivo.

## Optimización de columnas

En **Estructuras → Pórtico → Redimensionar**, con el pórtico calculado, sismo X/Y, **Dimensionar con espectro** y jaulas de todas las vigas y columnas, pulsa **Optimizar columnas P–Mx–My**. También entra desde **Calcular propuesta** si solo quedan excesos biaxiales y quedan iteraciones. Para limitar el alcance activa la selección. Con aumento máximo cero se prueba solo el armado. Permite reajustar las vigas contiguas si deben moverse sus caras de apoyo.

Compara en la vista previa el armado, la sección en los ejes del edificio, el uso máximo y los avisos. Confirma solo después de revisar la propuesta. Al aplicar, Blender reconstruye las jaulas, recalcula y revierte la edición si el resultado deja de ser admisible o distinto del previsto. La memoria HTML y el vínculo de Lumora muestran las cantidades del conjunto y el nudo y la combinación determinantes de cada columna antes y después. Los casos críticos pueden cambiar. Tras una edición se debe recalcular.

### Criterios del optimizador

- Se evalúa primero la sección actual. Se prueban incrementos centrados en X, Y o ambos por paso, manteniendo ejes, conectividad y restricciones de edición. Se actualizan las caras y los anclajes de vigas afectados. Se excluyen del cambio de distribución las columnas con empalmes o arranques declarados y los modelos con malla local, refinamiento o aberturas.
- En cada sección se ensayan hasta 96 distribuciones por columna, priorizando áreas de acero próximas a la inicial. Se considera el diámetro existente y Ø16, 18, 20, 22, 25, 28 y 32 mm, con cuantía entre 1 % y 3 %, recubrimiento mínimo de búsqueda de 40 mm y separación libre según barra y árido. Se prueban cercos de diámetro igual o mayor que el actual, con ganchos y trabas, y pasos entre 50 y 100 mm en incrementos de 5 mm, sin relajar el paso anterior ni los límites geométricos. Son opciones de búsqueda. Verifica disponibilidad, durabilidad, doblado y separación efectiva en obra.
- Se reutilizan el diagrama de interacción por compatibilidad de deformaciones, la magnificación de momentos y el diseño por capacidad (NEC-SE-HM §4.3 y ACI 318S-14 §§6.6.4, 18.7–18.8 y capítulos 21 y 22). Se conserva la terna P, Mx, My de cada combinación en cada extremo, incluidas las cotas espectrales descritas arriba. La preselección comprueba detallado y cortante por momentos probables. Se comparan hasta cuatro jaulas por columna, ordenadas por masa y uso, combinadas por posición en la lista.
- Por cada geometría se recalculan rigidez, peso, fuerzas, espectro y estabilidad. Para cada conjunto candidato se vuelven a verificar todos los elementos y nudos. Se descartan pérdidas de cobertura, nuevos incumplimientos, aumentos de controles pendientes y exceso nuevo o agravado de deriva en cualquier piso o dirección, tanto estática como espectral (límite 2 % para este sistema, NEC-SE-DS 2015, tabla 7 y §§6.3.8–9). Se minimizan primero los excesos biaxiales y totales, luego el incremento bruto de hormigón en columnas y el peso de sus jaulas. La búsqueda es acotada. No garantiza el mínimo global ni evalúa precios.
- Revisa cambios de sección entre plantas, continuidad de barras, longitudes de desarrollo y empalmes, interferencias, cimentaciones, requisitos de confinamiento y la edición contractual. Un resultado sin excesos calculados conserva los controles que requieren revisión profesional.

### Ensayo reproducible de una planta

En `tests/test_steel_columns.py` se parte de la primera iteración del pórtico armado de `IterativeSearch`, con espectro, paso de 50 mm y aumento disponible de 150 mm. Es un caso diferente del ensayo modal de ocho pisos. En Blender se puede reproducir la aplicación con `tests/check_blender_columns.py`. La variable opcional `FRAME_DEMO` indica la carpeta de salida de ambas escenas, la memoria y el JSON.

| Indicador del ensayo | Antes | Después |
| --- | ---: | ---: |
| C00, C04, C60 y C64, sección X × Y | 400 × 400 mm | 450 × 400 mm |
| Barras longitudinales | 12 Ø22 | 6 Ø32 |
| Estribo y paso máximo | Ø12 cada 90 mm | Ø12 cada 65 mm |
| Extremos con exceso biaxial | 4 | 0 |
| Uso máximo P–Mx–My | 104,16 % | 91,34 % |
| Deriva espectral máxima | 0,1413 % | 0,1230 % |
| Acero del conjunto | 1 937,95 kg | 1 864,40 kg |
| Hormigón del conjunto | 16,6944 m³ | 16,9184 m³ |

Se revisaron 28 combinaciones en cada uno de ocho extremos y 16 casos de nudo. Pasar de 36 a 180 divisiones angulares dio 91,32 % de uso máximo. La comprobación de sensibilidad usa el mismo motor. El aumento en columnas fue de 0,240 m³ y el incremento neto de 0,224 m³ al reajustar las vigas B0 y B4. Se mantienen 53 controles por revisar, entre ellos cierres, empalmes, nudos, arranques y zapatas. Estos resultados corresponden al ensayo y requieren validación profesional antes de trasladarlos a una obra.

## Criterios y resultados

Referencia de cálculo preliminar para edificios en Ecuador según [NEC-SE-DS 2015, §§ 3.3.1, 3.5.1, 6.2.2 y 6.3.6 a 6.3.9](https://www.mit.gob.ec/wp-content/uploads/downloads/2026/03/2.-NEC-SE-DS-Peligro-Sismico-Diseno-sismorresistente.pdf). Comprueba la edición contractual, el sistema estructural, las condiciones para usar R y los requisitos del sitio.

- Se exige al menos el 90 % de la masa sísmica por separado en X y en Y. Hay que incluir también todos los modos significativos. Aumenta el objetivo y contrasta la estabilidad de los resultados locales. El porcentaje por sí solo no demuestra suficiencia.
- La masa traslacional concentrada por nudo es su peso sísmico dividido por 9,80665 m/s². Los modos están normalizados a masa generalizada unitaria. Se conserva un mínimo de seis modos positivos cuando están disponibles para el intercambio previo y se completa el grupo de períodos próximos al corte (0,5 %). Estas dos últimas decisiones son numéricas.
- El espectro general de aceleraciones usa 5 % de amortiguamiento. Para modos superiores con T inferior a T₀ se usa la rama ascendente. Las ordenadas de la tabla están en g. Se combinan las respuestas modales con signo, después de calcular las diferencias entre pisos y los cortes por nivel. Los máximos de distintos pisos o componentes pueden ocurrir en instantes distintos.
- CQC considera la interacción modal requerida en un modelo tridimensional. SRSS permite estimar la sensibilidad a ignorar la correlación, especialmente con períodos próximos. Para cada eje y método se informa el cortante elástico, el reducido por I/(R φP φE), el ajuste y el valor final. El factor aplicado al elástico es el mayor de I/(R φP φE), 1/R y α V estático / V elástico. Se usa α = 0,80 para estructuras regulares y 0,85 si se declara irregularidad o se reduce φP o φE. El estático procede del método equivalente del pórtico con Ta.
- Los desplazamientos son medias por piso ponderadas por masa, bajo la demanda reducida y ajustada. La deriva amplificada es 0,75 R veces la deriva elástica de entrepiso. Verifica también extremos de planta, torsión, estabilidad, límites por sistema y modos superiores.

## Torsión accidental y estabilidad

La primera tabla mantiene el espectro con las masas centradas como referencia. Las tablas siguientes usan cuatro nuevas extracciones modales con la misma rigidez, objetivo de masa y amortiguamiento. **X+** es excitación X con masa hacia +Y, **X−** hacia −Y. En **Y±** se desplazan las masas hacia ±X. Los signos se mantienen comunes a todos los pisos de cada escenario.

- **Masa desplazada**. La excentricidad inicial es ±5 % de la dimensión máxima transversal del piso. Se usan las coordenadas de los nudos y los límites de losas disponibles. Un giro ajustado por mínimos cuadrados ponderados por masa traslada los puntos de masa sin cambiar su inercia polar respecto al nuevo centro. Se aplica T C Tᵀ a la flexibilidad XY mediante trabajo virtual. En diafragmas rígidos equivale a mover el centro del diafragma. En los flexibles se conserva la deformación residual de los nudos como aproximación. Revisa pisos con varias alas desconectadas y extrapolaciones de borde.
- **Irregularidad**. La deriva máxima de extremo se contrasta con 1,2 veces el promedio de ambos extremos bajo el 5 % inicial. En los pisos irregulares, Ax se calcula con los desplazamientos de los extremos, mediante (δmáx / (1,2 δprom))², entre 1 y 3. Se adopta el mayor Ax de ambos signos por eje y piso a partir de CQC y se repite el cálculo con la excentricidad amplificada. Se mantiene la razón inicial en la tabla. El hallazgo eleva el mínimo del espectro excéntrico a 85 % del estático y solicita verificar φP. Los coeficientes ingresados siguen bajo responsabilidad del proyectista.
- **P-Δ**. Por caso, método y piso, Qi = P Δ / (V h), con P acumulada sin mayorar (D + L + Lr), Δ el desplazamiento relativo elástico reducido del centro de masas y V el cortante ajustado en la dirección excitada. Se usa f = 1 por debajo de 0,10 y f = 1/(1 − Qi) entre 0,10 y 0,30, incluidos ambos extremos. Se amplifican los cortantes, momentos y derivas del piso. Si Qi supera 0,30 o V es indeterminado, se muestra la referencia inicial y quedan pendientes las magnitudes afectadas y su envolvente. Comprueba la estabilidad con un método más riguroso o rigidiza la estructura.
- **Direcciones**. Tras combinar modos y aplicar P-Δ se conserva, para cada efecto, el mayor módulo de los signos de cada excitación. Se informan tanto ejes no concurrentes (mayor módulo entre X e Y) como ±√(Ex² + Ey²). Se combina una misma componente en la misma ubicación antes de buscar la deriva máxima de borde. La torsión acumula los momentos de las fuerzas superiores alrededor del centro original del piso. Los máximos por componente se presentan en valor absoluto y pueden ocurrir en momentos distintos.

Para los sistemas de hormigón armado y acero del pórtico, se advierte si la deriva de borde CQC supera el 2 % en cada regla horizontal (NEC-SE-DS §4.2.2, tabla 7). El aviso indica el piso y eje críticos. Las filas afectadas quedan marcadas en `direcciones.csv`. Una buena coincidencia entre motores es compatible con un exceso de deriva. La mampostería requiere un límite distinto y está fuera de este modelo.

El ZIP contiene `torsion-pdelta.csv` por escenario y `direcciones.csv` por regla horizontal. El grupo **NEC CQC · X+** permite revisar la excentricidad, Ax, Qi, fP-Δ, cortante, vuelco, torsión y deriva de ambos extremos. El grupo **NEC CQC · Raíz X² + Y²** muestra la envolvente. Los grupos SRSS sirven para contraste.

## Alcance numérico y pendientes

La matriz frontal dispersa se factoriza una vez y se aplica por bloques a √M P K⁻¹ Pᵀ √M. P selecciona los grados XY con masa. La extracción de Krylov usa proyección de Rayleigh–Ritz, reortogonalización y residuo relativo máximo de 10⁻⁶. Los problemas de hasta 48 grados con masa admiten flexibilidad directa. En mallas adaptativas se extraen modos en la malla aceptada.

El espacio de búsqueda se limita a 256 vectores y se reduce según un presupuesto de trabajo de 96 MiB para las bases. El ensamblaje, los factores y los resultados requieren memoria adicional. Si falta cobertura o precisión, se informa el pendiente y se conserva el cálculo estático. Revisa conectividad, masas, discretización y rigidez. No bajes el objetivo por debajo del mínimo. Si el sitio requiere un espectro específico o se ingresó una ordenada aislada, queda pendiente incorporar la curva completa.

El intercambio externo por flexibilidad admite 192 cargas unitarias XY y de interfaz en total. Si al incluir las masas se supera ese número, `frame.json` indica `modalNotice` y se omite la comparación modal externa. Si solo las interfaces ya exceden el máximo, divide la referencia externa. El análisis local conserva su cobertura.

El alcance es espectral horizontal con amplificación P-Δ por piso. Quedan el análisis geométricamente no lineal, la componente vertical cuando corresponda y la verificación espectral local de muros con aberturas. Los sistemas con disipadores requieren análisis específicos. Se requiere revisión profesional antes de diseñar.

La comparación NEC recalcula cada escenario con la flexibilidad del motor identificado por su archivo y una misma masa, gravedad, espectro, corte estático y regla de combinación. Un resultado de ETABS requiere ejecutar el conector CSI en Windows con una licencia válida y devolver el JSON de esa revisión con los casos unitarios. El procedimiento no importa resultados de casos espectrales nativos ni certifica que su configuración coincida. Las referencias incompletas quedan pendientes.

## Comprobación reproducible

`tests/test_frame_design.py` contrasta las combinaciones en secciones interiores, columnas, vigas, saltos de cortante de muros y propuestas sin armado. En el ensayo rígido de ocho pisos se contrastan con OpenSees las 12 acciones de extremo de 104 tramos para cuatro escenarios, mediante cargas unitarias independientes en los centros desplazados. Esta prueba numérica no valida todos los casos de aplicación del reglamento.

`tests/test_frame_nec.py` comprueba el trabajo virtual, el signo de la excentricidad, los límites de estabilidad, las envolventes y el tratamiento de paquetes CSI sintéticos. `tests/reference_frame_nec.py`, ejecutado desde `check_frame_opensees.py`, carga centros desplazados en el modelo rígido de OpenSees y obtiene independientemente la flexibilidad de 24 coordenadas de piso. Se contrastan períodos, Qi, torsión, cortante y derivas de borde por ambos métodos y los cuatro signos.

`tests/test_frame_spectrum.py` compara con la solución densa y comprueba masa, signos, mínimos y fallos de convergencia. El pórtico de ocho pisos a 95 % necesita 17 modos con diafragma flexible y 11 con rígido. `tests/check_frame_opensees.py` contrasta flexibilidades, formas y subespacios. En el caso flexible compara además períodos y masas con el análisis propio de OpenSees y reconstruye ambos cortantes elásticos con esas masas y frecuencias y las mismas ordenadas espectrales.
