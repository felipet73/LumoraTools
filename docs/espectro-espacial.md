# Espectro horizontal del pórtico espacial · 0.254

## En Blender y Lumora

1. En **Lumora → Estructuras → Pórtico**, revisa masas, apoyos, niveles, ejes, rigideces y diafragmas. Activa **Sismo estático y espectral X/Y** y completa los datos del sitio. Para revisar solo los modos puedes dejar el sismo desactivado.
2. Configura **Objetivo de masa por eje (%)** entre 90 y 100. Genera el modelo, revisa la geometría y calcula. Repite estos pasos si cambias el objetivo. El cálculo conserva la revisión de cada intercambio.
3. En **Respuesta modal**, revisa los dos acumulados, el residuo, los primeros períodos y el ajuste del cortante. Elige X o Y y el número del piso desde la base. Comprueba que la cota corresponda al entrepiso que quieres estudiar.
4. Con el vínculo de Blender activo, revisa en la integración estructural de Lumora la tabla de participación y la respuesta por piso. La memoria HTML funciona también sin conexión. El ZIP incluye `modal.csv` y, cuando hay espectro, `espectro.csv`. Ambos identifican la revisión.
5. Para [contrastar con ETABS y OpenSees](respuesta-lateral.md), genera el paquete de la misma revisión. La comparación usa las masas de Blender y las flexibilidades de los motores. Las tablas espectrales muestran el cálculo local de Blender. Los resultados de las combinaciones estáticas y del armado siguen separados.

## Criterios y resultados

Referencia de cálculo preliminar para edificios en Ecuador según [NEC-SE-DS 2015, §§ 3.3.1, 6.2.2 y 6.3.9](https://www.mit.gob.ec/wp-content/uploads/downloads/2026/03/2.-NEC-SE-DS-Peligro-Sismico-Diseno-sismorresistente.pdf). Comprueba la edición contractual, el sistema estructural, las condiciones para usar R y los requisitos del sitio.

- Se exige al menos el 90 % de la masa sísmica por separado en X y en Y. Hay que incluir también todos los modos significativos. Aumenta el objetivo y contrasta la estabilidad de los resultados locales. El porcentaje por sí solo no demuestra suficiencia.
- La masa traslacional concentrada por nudo es su peso sísmico dividido por 9,80665 m/s². Los modos están normalizados a masa generalizada unitaria. Se conserva un mínimo de seis modos positivos cuando están disponibles para el intercambio previo y se completa el grupo de períodos próximos al corte (0,5 %). Estas dos últimas decisiones son numéricas.
- El espectro general de aceleraciones usa 5 % de amortiguamiento. Para modos superiores con T inferior a T₀ se usa la rama ascendente. Las ordenadas de la tabla están en g. Se combinan las respuestas modales con signo, después de calcular las diferencias entre pisos y los cortes por nivel. Los máximos de distintos pisos o componentes pueden ocurrir en instantes distintos.
- CQC considera la interacción modal requerida en un modelo tridimensional. SRSS permite estimar la sensibilidad a ignorar la correlación, especialmente con períodos próximos. Para cada eje y método se informa el cortante elástico, el reducido por I/(R φP φE), el ajuste y el valor final. El factor aplicado al elástico es el mayor de I/(R φP φE), 1/R y α V estático / V elástico. Se usa α = 0,80 para estructuras regulares y 0,85 si se declara irregularidad o se reduce φP o φE. El estático procede del método equivalente del pórtico con Ta.
- Los desplazamientos son medias por piso ponderadas por masa, bajo la demanda reducida y ajustada. La deriva amplificada es 0,75 R veces la deriva elástica de entrepiso. Verifica también extremos de planta, torsión, estabilidad, límites por sistema y modos superiores.

## Alcance numérico y pendientes

La matriz frontal dispersa se factoriza una vez y se aplica por bloques a √M P K⁻¹ Pᵀ √M. P selecciona los grados XY con masa. La extracción de Krylov usa proyección de Rayleigh–Ritz, reortogonalización y residuo relativo máximo de 10⁻⁶. Los problemas de hasta 48 grados con masa admiten flexibilidad directa. En mallas adaptativas se extraen modos en la malla aceptada.

El espacio de búsqueda se limita a 256 vectores y se reduce según un presupuesto de trabajo de 96 MiB para las bases. El ensamblaje, los factores y los resultados requieren memoria adicional. Si falta cobertura o precisión, se informa el pendiente y se conserva el cálculo estático. Revisa conectividad, masas, discretización y rigidez. No bajes el objetivo por debajo del mínimo. Si el sitio requiere un espectro específico o se ingresó una ordenada aislada, queda pendiente incorporar la curva completa.

El intercambio externo por flexibilidad admite 192 cargas unitarias XY y de interfaz en total. Si al incluir las masas se supera ese número, `frame.json` indica `modalNotice` y se omite la comparación modal externa. Si solo las interfaces ya exceden el máximo, divide la referencia externa. El análisis local conserva su cobertura.

El alcance es lineal horizontal de primer orden. Quedan por incorporar la redistribución de masas por torsión accidental, la componente vertical, la combinación direccional, P-Δ en la respuesta espectral y las envolventes espectrales para el dimensionamiento de cada miembro. Los sistemas con disipadores requieren análisis específicos. Se requiere revisión profesional antes de diseñar.

## Comprobación reproducible

`tests/test_frame_spectrum.py` compara con la solución densa y comprueba masa, signos, mínimos y fallos de convergencia. El pórtico de ocho pisos a 95 % necesita 17 modos con diafragma flexible y 11 con rígido. `tests/check_frame_opensees.py` contrasta flexibilidades, formas y subespacios. En el caso flexible compara además períodos y masas con el análisis propio de OpenSees y reconstruye ambos cortantes elásticos con esas masas y frecuencias y las mismas ordenadas espectrales.
