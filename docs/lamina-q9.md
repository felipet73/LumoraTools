# Tablero cuadrático y recuperación en puntos de Gauss · 0.239

En el estudio de cauces elige el tablero de lámina, el contacto sin tracción, el barrido adaptativo, la malla local y los [cortes físicos](cortes-union.md). Activa **Lámina cuadrática Q9** y vuelve a calcular la rasante. La opción añade `order: 2` en `river.shell.contact`. Si se omite, las versiones anteriores conservan MITC4. Actualiza ambos complementos y el editor antes de intercambiar resultados Q9.

- En Blender revisa la malla y las propiedades de las guías **MEF · Corte** por vano, viga y posición. En Civil 3D se recalcula el intercambio y se añaden los máximos por vano al resumen y los valores de corte a los contornos. Las guías se excluyen de las cantidades de material.
- Para contrastar dos mallas selecciona la misma alternativa, geometría, apoyos, vehículo y dimensiones del corte. Distingue la torsión T de la viga (kN·m) del momento torsor Mxy de la lámina (kN·m/m). Los rangos Δ son variaciones durante el paso vehicular. La variación entre mallas se informa por separado.
- Se conservan los controles de equilibrio, contacto, dos refinamientos sucesivos, barrido vehicular y comprobación cruzada. Una alerta de malla o barrido sigue requiriendo revisión aunque un máximo aislado se estabilice. El tope de 1.800 nudos geométricos incluye los de borde, interiores y dependientes.

## Formulación y datos

Lámina Mindlin isoparamétrica de nueve nudos, cinco grados de libertad por nudo y base bicuadrática de Lagrange. Cada componente covariante de cortante transversal se interpola desde dos puntos en su dirección de derivación. Se integra la rigidez con 3×3 puntos de Gauss y se comprueba el signo del jacobiano. Los bordes no conformes se proyectan con interpolación cuadrática. El mismo orden se usa para presión de ruedas, resortes y el promedio sobre el ancho del alma. La viga excéntrica conserva sus segmentos lineales.

Se recuperan Mx, My, Mxy, Nx, Ny y Nxy en nueve puntos por panel y caso. Para cada intersección de panel y corte se usa otra regla 3×3 sobre el área recortada con el jacobiano de la planta curva. Se suman contribuciones con signo antes de obtener extremos y rangos. La torsión de viga procede del equilibrio de segmentos. Los máximos puntuales y los promedios físicos se controlan por separado.

En cada `contact.local.history[].cuts` y `contact.local.final.cuts` se mantienen las trece columnas anteriores y se añaden ΔT, |Mxy| y ΔMxy. Cada fila de `cuts.gauss` representa un vano y contiene exponente m, tolerancia, máximo |Mxy| en Gauss, máximo |T| en segmentos y máximos ΔMxy y ΔT. Solo se guardan envolventes y cortes, sin volcar el campo completo de cada caso.

Cada vano compara los cortes homólogos con el máximo de las diferencias absolutas dividido por el máximo de ambas mallas para ese campo y vano (mínimo 10⁻⁶). Se controlan T, Mxy y los rangos de tensión en la fibra superior, momento de losa, T y Mxy elevados a m. Se comparan además los cuatro extremos por vano, elevando los dos rangos a m. Son indicadores de sensibilidad del cálculo de fatiga. El daño de cada detalle requiere su categoría, historia de cargas y curva S–N.

## Contraste del tercer vano

Alternativa 4 de R1 de la versión 0.238, tablero continuo de 16 m, tres vanos, seis vigas, radio 75 m, esviaje 12°, cortes de 0,60 × 0,45 m y m = 3. Se recalculó el tablero de la misma geometría, sin volver a optimizar las alternativas. Variaciones de la última pareja de mallas en los 30 cortes del vano 3, con barrido espacial común.

| Elemento | Paneles iniciales por vano | Fracción a refinar | Nudos finales | T | (Δσ)³ | (ΔM losa)³ |
|---|---:|---:|---:|---:|---:|---:|
| MITC4 | 4 | 17 % | 1.132 | 34,95 % | 40,04 % | 60,22 % |
| Q9 | 4 | 17 % | 1.277 | 15,48 % | 48,15 % | 47,53 % |
| Q9 | 4 | 8 % | 1.393 | 6,36 % | 43,85 % | 26,20 % |
| Q9 | 7 | 5 % | 1.569 | 9,06 % | 10,20 % | 24,19 % |

**El tercer vano sigue pendiente.** Con Q9 al 17 % la siguiente malla supera el límite. Al 8 % y 5 % se agotan seis pasadas. En la última prueba la variación de Mxy puntual es 1,89 %, la de T de segmento 4,24 % y la de (ΔT de segmento)³ 6,72 %. El peor cambio del barrido es 10,4 % en el último paso. No extrapolar estos resultados a otros puentes. Conviene contrastar los cortes más sensibles mediante refinamiento dirigido por sus rangos y por la posición de ejes móviles.

## Alcance normativo

La [NEVI-12, vol. 2A, §2A.204.6.3 (4)](https://www.mit.gob.ec/wp-content/uploads/downloads/2013/12/01-12-2013_Manual_NEVI-12_VOLUMEN_2A.pdf) remite al marco AASHTO para puentes y trata el ancho de la sección. Se mantienen las [referencias de anteproyecto](contacto-tablero.md). Q9, la cuadratura, las dimensiones de los cortes y el 5 % son decisiones del estudio. Falta contrastar con el volumen 2B, la edición de diseño contractual, las cargas, fisuración y detalles de unión reales y un cálculo independiente. Esta comparación numérica no certifica cumplimiento ni habilita el dimensionamiento definitivo.

