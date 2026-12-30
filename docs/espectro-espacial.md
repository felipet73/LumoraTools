# Espectro horizontal del pórtico espacial · 0.255

## En Blender y Lumora

1. En **Lumora → Estructuras → Pórtico**, revisa masas, apoyos, niveles, ejes, rigideces y diafragmas. Activa **Sismo estático y espectral X/Y** y completa los datos del sitio. Para revisar solo los modos puedes dejar el sismo desactivado.
2. Configura **Objetivo de masa por eje (%)** entre 90 y 100. Genera el modelo, revisa la geometría y calcula. Repite estos pasos si cambias el objetivo. El cálculo conserva la revisión de cada intercambio.
3. En **Respuesta modal**, revisa los dos acumulados, el residuo, los primeros períodos y el ajuste del cortante. Elige X o Y y el número del piso desde la base. Comprueba que la cota corresponda al entrepiso que quieres estudiar.
4. Con el vínculo de Blender activo, revisa en la integración estructural de Lumora la tabla de participación y la respuesta por piso. La memoria HTML funciona también sin conexión. El ZIP incluye `modal.csv` y, cuando hay espectro, `espectro.csv`. Ambos identifican la revisión.
5. Para [contrastar con ETABS y OpenSees](respuesta-lateral.md), genera el paquete de la misma revisión. La comparación usa las masas de Blender y las flexibilidades de los motores. Las tablas espectrales muestran el cálculo local de Blender. Los resultados de las combinaciones estáticas y del armado siguen separados.

6. Para las revisiones anteriores a 0.255 vuelve a generar y calcular. Importa de nuevo el JSON de cada motor si la revisión guardada carece de resultados excéntricos. En **Derivas, modos y espectro NEC**, selecciona el par de motores y el grupo NEC. La memoria y Lumora permiten escoger el caso por nombre. El ZIP incluye la comparación en `respuesta.csv`.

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

El alcance es espectral horizontal con amplificación P-Δ por piso. Quedan el análisis geométricamente no lineal, la componente vertical cuando corresponda y las envolventes espectrales de esfuerzos para dimensionar cada miembro. Los sistemas con disipadores requieren análisis específicos. Se requiere revisión profesional antes de diseñar.

La comparación NEC recalcula cada escenario con la flexibilidad del motor identificado por su archivo y una misma masa, gravedad, espectro, corte estático y regla de combinación. Un resultado de ETABS requiere ejecutar el conector CSI en Windows con una licencia válida y devolver el JSON de esa revisión con los casos unitarios. El procedimiento no importa resultados de casos espectrales nativos ni certifica que su configuración coincida. Las referencias incompletas quedan pendientes.

## Comprobación reproducible

`tests/test_frame_nec.py` comprueba el trabajo virtual, el signo de la excentricidad, los límites de estabilidad, las envolventes y el tratamiento de paquetes CSI sintéticos. `tests/reference_frame_nec.py`, ejecutado desde `check_frame_opensees.py`, carga centros desplazados en el modelo rígido de OpenSees y obtiene independientemente la flexibilidad de 24 coordenadas de piso. Se contrastan períodos, Qi, torsión, cortante y derivas de borde por ambos métodos y los cuatro signos.

`tests/test_frame_spectrum.py` compara con la solución densa y comprueba masa, signos, mínimos y fallos de convergencia. El pórtico de ocho pisos a 95 % necesita 17 modos con diafragma flexible y 11 con rígido. `tests/check_frame_opensees.py` contrasta flexibilidades, formas y subespacios. En el caso flexible compara además períodos y masas con el análisis propio de OpenSees y reconstruye ambos cortantes elásticos con esas masas y frecuencias y las mismas ordenadas espectrales.
