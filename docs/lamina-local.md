# Unión losa–viga y malla local · 0.237

En el estudio de cauces activa el tablero de lámina, [contacto sin tracción y barrido adaptativo](apoyo-parcial.md) y **Malla local dispersa**. Selecciona el porcentaje de paneles a dividir por pasada y revisa cargas, materiales, rigidez, fatiga y tolerancia del proyecto. Pulsa **Calcular rasante**. En cada alternativa revisa el historial antes de interpretar secciones o costos. Civil 3D 2027 recalcula la propuesta y Blender muestra la malla en **MEF · Lámina**. Los archivos sin `river.shell.contact.local` conservan el método anterior.

## Cálculo

- `local` es un entero de 5 a 30. Se ordenan los paneles por área, envolvente local de flexión y torsión, proximidad a apoyos y paso de ruedas. Cada panel elegido se divide en cuatro. La selección es independiente de las restantes filas y columnas. Se admiten hasta seis pasadas y 1 800 nudos geométricos, incluidos los dependientes. El límite responde al costo de las matrices de desplazamientos de los casos móviles. En modelos grandes el cálculo puede tardar varios minutos.
- Los nudos intermedios en un borde grueso interpolan recursivamente sus dos extremos. Se proyectan las coordenadas y los cinco grados de libertad, las matrices mediante TᵀKT, y las cargas y resortes mediante la misma interpolación. Cada alma une los nudos independientes sobre su eje. Los vanos separados conservan sus extremos y apoyos independientes.
- Blender usa factorización dispersa por bloques y Civil 3D Cholesky de perfil variable. Se reutilizan los factores en todos los casos de la misma malla, incluida la flexibilidad para liberar los resortes a tracción. Las columnas de cargas y desplazamientos siguen siendo densas.
- En cada nudo común se suman los dos momentos de la lámina y de las almas excéntricas en los ejes del modelo. No hay pares exteriores en estos grados de libertad. Se reparte el desequilibrio entre los tramos incidentes, se proyecta sobre cada eje y se impone M₀ − M₁ = VL manteniendo el momento medio corregido. Se recupera la tensión longitudinal en la fibra superior del alma por caso con (N + 6M/h)/(bh), en la convención de la fila axial del elemento. Se informa el valor absoluto de cálculo y el rango móvil en MPa por viga y vano. El residuo máximo de momentos previo a corregir se exige ≤ 10⁻⁵ kN·m.
- La comparación entre mallas y barridos incorpora la variación de la tensión y la del rango elevado al exponente de fatiga. Se mantienen las envolventes originales, el daño equivalente con armado fijo, los controles de equilibrio, las dos comprobaciones consecutivas y el contraste combinado. Un residuo pequeño por sí solo no demuestra convergencia. La tensión de hormigón recuperada es un indicador de discretización. La verificación de fatiga del acero conserva su cálculo independiente.

## Intercambio y control

`contact.local.cells` almacena [índice longitudinal, índice transversal, lado] en unidades de 1/64 de cada intervalo de la malla inicial `x`, `y`. Los índices longitudinales recorren los vanos en orden. `splits` identifica en cada pasada los índices de los paneles divididos en la lista anterior, comenzando por cero. Los hijos se recorren primero por estación y después por coordenada transversal. Lumora reconstruye la malla para comprobar los nudos geométricos y los independientes de cada paso. `history` contiene un registro por malla al paso vehicular inicial. `final` corresponde al último barrido. Cada registro incluye nudos independientes, residuo en kN·m y pares [tensión, rango] por vano y por viga de menor a mayor coordenada transversal.

En la prueba curva de dos vanos de 4 m, radio 75 m, esviaje 12° y refinamiento del 17 % durante dos pasadas, se obtienen 60 paneles, 84 nudos, 67 independientes y 12,5 % de apertura máxima. Se comparan también vanos separados, carga en arista con nudo dependiente, factorización frente a solución densa y un control estacionario. El caso móvil queda en revisión.

### Piloto del corredor

Las dos revisiones sintéticas conservan la geometría del cruce. Cada una compara ocho alternativas con seis refinamientos del 17 %, cuatro intervalos iniciales por vano y tolerancia del 5 %. Las alternativas 3, 4 y 7 estabilizan el barrido. Las ocho agotan las pasadas de malla antes de acreditar la convergencia conjunta.

En la alternativa 4 de tres vanos y 16 m, la malla alcanza 1 128 nudos geométricos y 1 030 independientes. El último cambio de lámina es 1,77 %, el de vigas 19,21 % y el del indicador de fatiga 34,40 %. En el segundo vano gobiernan las vigas 1 y 2 respectivamente para tensión recuperada y fatiga. Estos porcentajes miden sensibilidad entre mallas, sin indicar el porcentaje de resistencia consumida. Contrastar las concentraciones en los apoyos mediante cortes a distancias físicas fijas y una referencia independiente antes de aceptar el dimensionamiento.

## Alcance

Aplican las referencias de anteproyecto a [NEVI-12, vol. 2A §2A.102 y vol. 3 §504-3.02](contacto-tablero.md). Las tolerancias, reglas de refinamiento y recuperación son decisiones numéricas de Lumora. La idealización de unión rígida no resuelve conectores individuales, fisuración ni tensiones tridimensionales de soldadura. Antes de dimensionar se requiere contrastar el volumen 2B, combinaciones, tráfico, detalles de fatiga y criterios del contrato con el especialista y una solución independiente.

