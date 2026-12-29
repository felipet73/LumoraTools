# Refinamiento dirigido del tablero · 0.240

En Lumora activa [Lámina cuadrática Q9](lamina-q9.md) en el cálculo de rasante, marca **Refinar por torsión y fatiga** y elige el vano o todos los vanos. Vuelve a calcular. Los archivos previos mantienen el método anterior si se omite `river.shell.contact.focus`. El valor 0 considera todos los vanos y 1 a 5 dirige la prioridad a un vano. Cuando una alternativa tiene menos vanos se consideran todos. No se recortan las cargas móviles, el equilibrio ni las verificaciones del resto del puente.

En Blender revisa los objetos **MEF · Corte** y sus propiedades personalizadas. En Civil 3D 2027 verifica el intercambio con **LUMORARASANTE**. El resumen y las guías identifican la evolución de los cortes y las nuevas posiciones de los ejes. Los contornos **MEF · Eje móvil** representan posiciones de cálculo alternativas. No son cargas simultáneas ni partidas de obra. El visor distingue la variación de cada pareja de mallas de la variación del barrido final.

## Cómo se determina la siguiente malla

1. La serie Q9 regular se calcula con el barrido inicial fijo. Al agotar las pasadas o el espacio para otra subdivisión regular, se comparan las dos últimas mallas si hay dos disponibles. Los cortes físicos se mantienen en la misma ubicación.
2. En cada corte se toma el mayor cambio de |T|, |Mxy|, (Δσ)ᵐ, (ΔM de losa)ᵐ, (ΔT)ᵐ y (ΔMxy)ᵐ. Cada diferencia absoluta se divide por el máximo del mismo campo en ambas mallas del vano, con piso de 10⁻⁶. Se incluyen los cortes cuyo cambio supera la tolerancia.
3. Los paneles candidatos se ordenan por el error multiplicado por la fracción de la ventana del corte que cubren en coordenadas del tablero. Se conservan en cola los cortes aún sin atender. Cada pasada permite una subdivisión por corte y por panel, hasta tres pasadas adicionales. El presupuesto reparte el margen hasta 1.800 nudos, reservando como máximo 16 nuevos por panel Q9. Se respeta la profundidad de la cuadrícula de 64 divisiones. Agotar el margen no implica convergencia.
4. En `contact.local.target`, `base` indica la última malla regular y `span` el vano efectivo. `hot` guarda índices de cortes sobre tolerancia por comparación y `picks` los atendidos en cada pasada. Los índices de las filas de `cuts.rows` empiezan en cero. Los rótulos de vano, viga y corte empiezan en uno. Un corte puede volver a superar el umbral.

## Ejes móviles

Se conserva la referencia uniforme hasta la última duplicación que deje al menos dos intervalos por vano bajo el límite global de 240. Se añaden dos barridos anidados. Se localizan los extremos positivos y negativos de T y Mxy de diseño y de las respuestas móviles de T, Mxy, σ, Mx y My por corte, considerando los sentidos, vehículos, ejes de referencia y bandas. Si hay pérdida de contacto, el rango móvil se obtiene restando el estado con carril de la respuesta de servicio. La ordenación de extremos se redondea a 10⁻⁷ para desempatar entre implementaciones. Los esfuerzos conservan su precisión.

Para elegir los intervalos a bisecar se multiplica la longitud por uno más la suma de votos en sus extremos. Cada extremo crítico aporta un voto, tres adicionales para los cortes del alcance elegido y ocho adicionales si superaron el umbral en alguna pasada dirigida. Se conservan todas las estaciones anteriores. Cada paso dirigido de `contact.nonlinear.steps` guarda las progresivas completas por vano en `stations`. Las dos comprobaciones de estabilidad vehicular se reinician al empezar esta etapa. Solo se acepta el conjunto si pasa también la malla y su contraste con el barrido final en los dos refinamientos previos.

## Caso de control R1 · alternativa 4

Tablero continuo de 16 m, tres vanos, seis vigas, radio de 75 m y esviaje de 12°. Se mantienen los 90 cortes de 0,60 × 0,45 m de la versión 0.239, siete paneles iniciales por vano, 5 % de paneles por pasada regular, exponente 3 y tolerancia 5 %. Se estudió la misma alternativa, sin repetir la búsqueda de trazado.

| Malla | Nudos | Cortes del vano 3 sobre el 5 % | T | (Δσ)³ | (ΔM de losa)³ | (ΔT)³ |
|---|---:|---:|---:|---:|---:|---:|
| Regular 6 | 1.569 | 12 | 9,06 % | 10,20 % | 24,19 % | 9,98 % |
| Dirigida 1 | 1.643 | 3 | 3,13 % | 2,60 % | 9,40 % | 6,71 % |
| Dirigida 2 | 1.713 | 4 | 5,06 % | 5,56 % | 19,70 % | 8,17 % |
| Dirigida 3 | 1.789 | 1 | 8,33 % | 3,50 % | 7,91 % | 9,48 % |

Se intervinieron los 12 cortes iniciales y otros dos detectados al recalcular. El corte 3.5.5 sigue sobre el umbral. Las posiciones de referencia pasaron de 64 a 72 y 80 intervalos por vano, con 7.230 casos en el último barrido. La variación global del barrido fue del 4,93 % y del 0,88 % en las dos pasadas dirigidas. **El barrido se estabilizó y la malla sigue pendiente.** El peor control global de fatiga entre mallas alcanzó el 12,69 %. Queda pendiente el contraste conjunto a paso vehicular final.

## Uso técnico

Se conserva el marco de [NEVI-12 vol. 2A, §2A.204.6.3 (4)](https://www.mit.gob.ec/wp-content/uploads/downloads/2013/12/01-12-2013_Manual_NEVI-12_VOLUMEN_2A.pdf) y su remisión a las especificaciones AASHTO para puentes. Las ponderaciones, el 5 %, los límites y las pasadas son decisiones numéricas de Lumora. La variación entre discretizaciones es un indicador de sensibilidad, sin cota garantizada del error. Los rangos elevados a m no acreditan la vida útil de un detalle. Se requiere contrastar con la edición contractual, el volumen 2B, el tránsito real, las categorías de fatiga, los apoyos y un modelo independiente antes del dimensionamiento definitivo.

