# Resistencia y vida a fatiga del tablero · 0.246

## Franjas de rodadura y extremos

En el estudio de caras descrito más abajo activa **Adaptar franjas de rodadura y extremos**. Con **Niveles adaptativos X e Y** elige 4 a 6, 5 a 7 o 6 a 8. Se divide la malla inicial de cuatro intervalos, con preferencia por los paños de mayor longitud y cobertura de huellas. Las bisecciones se reflejan en torno al eje, respetando las caras de vigas. En X se subdivide en función de la longitud de huella y distancia al borde. La adaptación responde a la geometría de las cargas. El barrido vehicular y sus posiciones se mantienen en las tres mallas.

Civil 3D y Blender reutilizan la factorización y acumulan extremos con signo por punto de Gauss y por resorte en lotes de posiciones. OpenSees emplea bloques de cargas sobre el operador de rigidez del modelo independiente. Así se evita mantener todos los desplazamientos simultáneamente. Descarga y contrasta un caso nuevo con el script de esta versión. La serie adaptativa usa el formato de contraste 5.

### R1 con 24 placas y 5.634 casos de fatiga por nivel

| Nivel | Nudos | D Q9 | D MITC4 | Cambio máximo Q9 | Cambio máximo MITC4 |
|---|---:|---:|---:|---:|---:|
| 4 | 7.081 | 0,126480 | 0,110218 | Referencia | Referencia |
| 5 | 8.585 | 0,166716 | 0,151820 | 25,68 % | 27,40 % |
| 6 | 10.185 | 0,154743 | 0,158903 | 7,84 % | 5,50 % |

En el nivel 6 la diferencia relativa del daño máximo entre motores fue de 2,62 %. La mayor discrepancia de las métricas de presión entre motores fue de 0,392 %. Se observaron picos de memoria del proceso de unos 758 MiB en el motor Python y 579 MiB en el contraste de OpenSees. Son mediciones del caso aislado, sin la interfaz de los programas.

**La fatiga puntual sigue pendiente.** Faltan dos incrementos consecutivos dentro del 5 %. En 54 de los 90 cortes el daño de referencia difiere más de un 10 % del modelo independiente. El límite de 12.000 nudos por dominio sigue activo. Los umbrales de comparación son controles numéricos internos. La similitud entre motores en una sola malla no acredita convergencia, vida útil ni cumplimiento de NEVI-12 o AASHTO.

## Serie anterior · 0.245

## Caras de las vigas y presión de contacto

En **Resistencia y vida a fatiga**, activa **Transferencia losa–viga–apoyo y cortes equivalentes**, **Homologar vigas y refinar extremos** y **Refinar caras y comparar presiones**. Elige la serie de tres mallas en **Divisiones entre caras**. La primera usa 2, 3 y 4 divisiones. Se puede continuar hasta la serie de 6, 7 y 8. Para comparar series conserva el resto de las condiciones, incluidas las estaciones longitudinales y el armado.

1. Recalcula la alternativa en Blender o con **LUMORARASANTE** en Civil 3D. Revisa la estabilidad en X y en Y por separado. Blender guarda los extremos y el estado en **MEF · Lámina** y las presiones en **MEF · Apoyo**. Civil 3D presenta las presiones por placa en el informe.
2. En Lumora importa el cálculo y descarga el caso de **Contraste independiente**. Usa NumPy, SciPy y OpenSeesPy con el script de esta versión.
3. Ejecuta `python scripts/bridge_opensees.py Puente.json Contraste.json`. La configuración del caso activa las caras automáticamente. Carga el resultado en Lumora y abre **Presión de contacto por placa**. Comprueba cada posición antes de interpretar diferencias en el daño.
4. Si cambia la serie, vuelve a calcular ambos lados. El formato `lumora-bridge-opensees-4` exige las mismas coordenadas de placas, mallas, sección, cargas, tráfico y dimensiones. Los formatos 2 y 3 siguen disponibles para casos anteriores sin este estudio.

### Procedimiento

- `shell.review.transverse=1` habilita el estudio. `faceEnd` opcional fija la división final de 4 a 8. A partir de la última malla longitudinal se fijan ambos bordes, los ejes y las dos caras de cada alma. Se conservan dos paneles Q9 a través de cada alma y se subdivide la losa libre entre las caras. Cada voladizo exterior recibe la mitad de las divisiones redondeada hacia arriba. MITC4 coloca un nudo en cada estación Q9, incluidos los puntos medios. Las nuevas líneas de la malla no añaden vigas, apoyos ni peso propio.
- Se integran sobre el ancho real del alma el desplazamiento vertical medio y su primer momento para recuperar el giro. En Q9 se integran los polinomios del elemento. La interfaz independiente usa la regla de Simpson en cada semialma sobre los cinco nudos de esa sección. En X interpola cuadráticamente sobre tres estaciones comunes. Ambas integraciones de la placa usan 3 × 3 puntos de Gauss por intervalo longitudinal recortado. Las reacciones vuelven a la estructura por trabajo virtual. Se conserva la flexibilidad de asiento configurada en kN/m³.
- Cada fila de `pressure` contiene X, Y locales en metros y cinco valores en kPa del camión de fatiga con peso propio. Son mínimo y máximo de la presión media de placa, mínimo y máximo puntuales entre las estaciones de Gauss y máximo rango en un mismo punto entre posiciones de carga. Se promedia la fuerza simultánea antes de formar envolventes. La tabla de presión de diseño original se conserva aparte. En vanos discontinuos cada extremo tiene sus propios apoyos.
- Los cálculos nativos liberan las zonas a tracción y limitan la presión física al contacto en compresión. El cálculo independiente es elástico y conserva la tracción como diagnóstico. Si aparece apertura se debe revisar el contacto unilateral y la comparación queda pendiente. Las presiones son de un modelo de asiento elástico, no mediciones en obra.
- El cambio de malla es el mayor cambio relativo de ΔM, ΔMxy, Δσ y D de la losa y sus extremos y de las cinco medidas de todas las placas. Se exigen equilibrio, contacto cerrado y dos cambios sucesivos dentro de tolerancia. La diferencia entre motores se examina aparte. Los promedios de los 90 cortes se siguen comparando con el modelo adaptativo de origen.
- El límite de cálculo del estudio Y es de 12.000 nudos por dominio. Se conserva la comprobación de límites del estudio previo en X. Si una malla excede el límite se informa el estudio incompleto. El máximo es un límite de cómputo y no garantiza memoria suficiente para todas las combinaciones. La matriz de desplazamientos Q9 por sí sola requiere aproximadamente 40 × nudos × (casos + 4) bytes, además de las matrices de rigidez, recuperación y contacto. La base de cargas de OpenSees y SciPy también puede requerir varios GB. Verifica los recursos del equipo antes de aumentar la resolución.

### Caso R1 · 24 placas y 5.634 casos de fatiga por malla

Se conservan los tres vanos continuos, las seis vigas, el barrido de 104 intervalos por vano y la geometría longitudinal final de la sección siguiente. Para el cálculo independiente también se repitieron 9.390 casos de resistencia por malla.

| Divisiones | Nudos | D a 50 años Q9 | D a 50 años MITC4 | Cambio máx. Q9 | Cambio máx. MITC4 |
|---|---:|---:|---:|---:|---:|
| 2 | 4.753 | 0,112163 | 0,073796 | Referencia | Referencia |
| 3 | 6.111 | 0,121983 | 0,101403 | 10,63 % | 27,63 % |
| 4 | 7.081 | 0,126480 | 0,110218 | 4,72 % | 8,74 % |

En la última malla la presión local máxima fue de 2.037,04 kPa en Q9 y 2.036,70 kPa en MITC4. La mayor diferencia relativa entre las cinco medidas de las 24 placas fue de 0,474 %. No hubo pérdida de contacto. La diferencia de D máxima de la losa es del 12,86 % entre motores. El cambio de D de toda la losa en MITC4 fue del 8,00 % en el último incremento. El 8,74 % de la tabla incluye también los extremos.

**La fatiga puntual sigue en revisión.** Q9 tiene un incremento dentro del 5 % y se requieren dos. El resultado externo aún excede la tolerancia. El valor de la malla adaptativa original D = 0,13355 se conserva. En 36 de los 90 cortes físicos el daño del modelo adaptativo se reproduce dentro del 10 % en MITC4. Revisar el refinamiento adicional en las franjas de rodadura y la recuperación de momentos junto a las caras. Los umbrales del 5 % y 10 % son criterios de este ensayo numérico. Aplican las limitaciones de la sección de alcance normativo.

## Homologación y fatiga puntual · 0.244

Activa **Homologar vigas y refinar extremos** debajo de **Transferencia losa–viga–apoyo y cortes equivalentes**. Elige de tres a seis mallas. Al exportar se guarda `shell.review.ends`. Recalcula la alternativa en Blender o Civil 3D y vuelve a cargarla en Lumora. El complemento de Blender añade las rigideces, la excentricidad y el daño de cada extremo al objeto **MEF · Lámina**. Civil 3D los muestra al ejecutar **LUMORARASANTE**. Los archivos sin la opción conservan el procedimiento anterior.

Para el contraste instala en tu entorno de cálculo NumPy, SciPy con SuperLU y OpenSeesPy. Ejecuta desde LumoraTools con el caso descargado en **Contraste independiente**.

```sh
python scripts/bridge_opensees.py Puente.json Nudos.json
python scripts/bridge_opensees.py Puente.json Caras.json --web-faces
```

Carga cada JSON en la misma alternativa. El formato `lumora-bridge-opensees-3` conserva el historial de las tres últimas mallas y los resultados completos de las dos últimas. El panel comprueba la geometría, las estaciones, las rigideces, la excentricidad, los picos por dominio, el cálculo de daño y los dos incrementos. El estudio previo usa el formato 2 y un refinamiento transversal diferente. No se pueden intercambiar los dos formatos.

### Qué cambia

- Cada viga tiene un alma rectangular de ancho b y altura h igual al peralte total menos el espesor de la losa. El centroide está por debajo del plano medio de la lámina a la mitad del peralte total. La lámina aporta la losa una sola vez. Se usa E = 4 700 000 √f’c por el factor de rigidez fisurada, con f’c en MPa y E en kN/m². EA = E b h, EI = E b h³/12, G = E/2,4 y GJ usa la constante de torsión rectangular de Saint-Venant. Se conserva la flexión en el plano vertical. La lámina toma la respuesta en planta sin añadir la flexión débil del alma.
- La nueva referencia usa un solo `elasticBeamColumn` con desplazamientos rígidos de extremo y láminas `ShellMITC4`. Se obtienen de OpenSees las matrices elásticas y las recuperaciones de fuerzas y tensiones mediante desplazamientos unitarios. La integración del ancho del alma proyecta la cinemática sobre la viga y devuelve las fuerzas por transposición. SciPy ensambla y resuelve el sistema disperso con esas matrices. Se comprueban simetría, residuo por carga unitaria y equilibrio vertical. La reacción de la placa usa la media y el primer momento del desplazamiento vertical sobre el ancho del alma. OpenSees conserva la aproximación elástica y advierte si hay tracción. En ese caso se requiere comprobar el contacto unilateral por separado.
- En el ensayo adicional se restringen en planta X e Y en una esquina inicial y X en la otra. Así se eliminan tres modos rígidos sin coaccionar toda la sección. La verificación adaptativa previa conserva sus condiciones de borde. Hay que contrastar con los grados de libertad de los aparatos de apoyo del proyecto.
- Cada extremo de un dominio ocupa dos longitudes de placa o un cuarto del vano extremo, lo que sea menor. En cada incremento se añade un intervalo en cada extremo, con cuatro subdivisiones nodales por intervalo. En el interior se mantienen las estaciones de malla. Los vanos continuos se analizan juntos. En tableros discontinuos se refinan los dos extremos de cada vano por separado. Se mantiene el mismo tráfico, armado y posiciones del último barrido del camión. Q9 resuelve el camión de fatiga en todas las mallas. OpenSees repite además las cargas de resistencia en las tres últimas.
- Las filas de `peaks` se agrupan de tres en tres por dominio. Representan losa completa, inicio y fin, con ΔM de flexión, ΔMxy (kN·m/m), Δσ (MPa) y D al horizonte. Se conservan los máximos de Gauss de cada componente, que pueden ocurrir en celdas o posiciones distintas. Cada cambio es el máximo relativo de esas cuatro magnitudes en todas las zonas. Se requieren dos incrementos sucesivos dentro de la tolerancia con equilibrio y compresión. El límite de 3.200 nudos comunes por dominio deja el estudio pendiente si impide terminar. El contraste con caras admite hasta 4.700 nudos por dominio.
- El ensayo de sensibilidad `--web-faces` conserva los nudos comunes e incorpora las dos caras físicas de cada alma como líneas adicionales en Y. Evalúa la sensibilidad transversal del modelo independiente. El criterio de estabilidad en X no permite certificar convergencia transversal ni sustituir el máximo de la malla adaptativa. La tabla de cortes compara las superficies fijas del modelo adaptativo con las del modelo externo. La tabla de extremos compara las dos mallas longitudinales equivalentes.

### Piloto R1 con la misma sección y posiciones de los ejes

Tres vanos continuos, seis vigas, radio de 75 m, esviaje de 12°, losa de 0,20 m y peralte de 0,80 m. El alma de 0,45 × 0,60 m tiene EA de 3.378.377,36 kN, EI de 101.351,32 kN·m², GJ de 51.305,16 kN·m² y excentricidad de 0,40 m. Se repiten 5.634 casos de fatiga. Los dos tramos terminales miden 0,60 m. En la malla final la separación longitudinal de nudos en esas zonas es 25 mm.

| Malla | Nudos comunes | D de losa Q9 | D de losa MITC4 | Cambio máximo Q9 | Cambio máximo MITC4 |
|---|---:|---:|---:|---:|---:|
| 4 | 2.349 | 0,086778 | 0,057271 | 1,200 % | Referencia |
| 5 | 2.581 | 0,086698 | 0,057284 | 0,545 % | 0,255 % |
| 6 | 2.813 | 0,087006 | 0,057313 | 0,426 % | 0,144 % |

Los últimos dos incrementos cumplen el criterio longitudinal del 5 % en cada motor. El daño máximo de losa difiere un 34,1 % entre motores. La mediana de las diferencias de D en los 90 cortes se reduce del 47,92 % al 8,91 %, aunque 41 cortes superan el umbral de contraste del 10 %. Esta comparación cambia la formulación de la viga, la malla y la restricción en planta del ensayo. No permite atribuir la mejora a un único factor. El máximo de daño de la malla adaptativa anterior (0,13355) sigue en la revisión. Revisar las caras del alma y el refinamiento transversal antes de aceptar la equivalencia.

La prueba transversal con `--web-faces` añade las caras del alma y da 3.321, 3.649 y 3.977 nudos. Los dos incrementos longitudinales cambian como máximo el 0,953 % y el 0,620 %. D de losa llega a 0,101569 y la diferencia con Q9 baja al 14,34 %. En cambio, la mediana de las discrepancias de D por corte aumenta al 15,27 % y 56 cortes superan el 10 %. Mantener las dos referencias y contrastar el refinamiento transversal de ambos motores, la distribución de las presiones y la respuesta en el borde libre.

Los criterios numéricos y la curva S-N son hipótesis del piloto, sujetos a las verificaciones de la sección de alcance normativo.

## Compatibilidad con 0.243

**Actualización del contraste externo.** Recalcular los resultados externos 0.242. Con la tangente reutilizada, ShellMITC4 podía conservar en sus secciones el estado de la carga anterior. La primera columna podía quedar a cero. La versión 0.243 ensambla las reacciones antes de cada consulta y contrasta las respuestas inicial y final con la recuperación elemento por elemento. El visor requiere `lumora-bridge-opensees-2`. El caso de entrada anterior se conserva. Se debe recalcular el caso en ambos complementos si se activa la transferencia.

## Uso del contraste anterior sin refinamiento longitudinal

1. En el estudio de rasante, activa la lámina del puente, contacto, barrido vehicular y **Resistencia y vida a fatiga**. Para la verificación adicional selecciona los cortes físicos, la lámina Q9 y **Transferencia losa–viga–apoyo y cortes equivalentes**. Activa el refinamiento dirigido y el submodelo para concentrar el cálculo en las uniones críticas. El bloque opcional `shell.review` mantiene la lectura de intercambios anteriores.
2. Revisa las cargas, los factores, la rigidez fisurada y los apoyos. Indica el tránsito pesado diario del carril de diseño, el crecimiento anual como fracción, el horizonte y la curva S-N del detalle. El ejemplo usa 100 pasos diarios, crecimiento del 1 %, 50 años y 150 MPa a 2 millones de ciclos con exponente 3. La separación entre los ejes traseros del camión de fatiga es 9,144 m, el incremento dinámico es 0,15, el factor de fatiga es 1, se aplica un ciclo equivalente por paso y el límite ilustrativo de rango es 120 MPa. Sustituye estos valores por los contractuales y documenta la fuente. El factor 1 representa una prueba de servicio.
3. Recalcula en Blender. En **MEF · Lámina** consulta las propiedades personalizadas de resistencia, daño, vida, apoyos contiguos y estabilidad. En Civil 3D 2027 usa **LUMORARASANTE** sobre el intercambio. El complemento recalcula los resultados y muestra el resumen en la línea de comandos antes de crear el perfil. Los campos nuevos son informativos y mantienen la clasificación previa de alternativas.
4. En Lumora abre **Lámina y fatiga → Resistencia y vida a fatiga → Contraste independiente**. Descarga el caso. En un entorno de cálculo con NumPy y OpenSeesPy ejecuta desde LumoraTools una de las siguientes órdenes. Cada ejecución conserva las dos últimas mallas y protege los archivos de salida existentes.

```sh
python scripts/bridge_opensees.py Puente.json Resultado.json --divisions 10 --edges 8
python scripts/bridge_opensees.py Masas-R1.json Resultado-R1.json --alternative 4 --divisions 10 --edges 8
```

   Con transferencia, añade `--refine-cuts` a la orden para conservar todas las cargas y aumentar las subdivisiones del voladizo de dos en dos. Se requieren dos incrementos estables, sin tracción y con cambio dentro de la tolerancia en cada corte, en el daño puntual y en la torsión puntual de losa. Al alcanzar 12 subdivisiones o el límite de memoria se conservan las dos últimas mallas resueltas y se avisa si el control queda pendiente. Para repetir un solo par utiliza `--edges 12` sin esa opción.

5. Importa el resultado en la misma alternativa. Se comprueban dimensiones, trayectoria, armado, cargas, controles de la curva, número de casos y suma de reacciones permanentes. Los resultados externos se consultan en memoria. Guarda el JSON junto con el caso y la revisión que lo originó. El umbral visual inicial del 10 % es editable. La diferencia de cada par usa como denominador el mayor valor absoluto. La coincidencia de los datos comprueba compatibilidad, no acredita la autoría del archivo.

El análisis externo se probó con OpenSeesPy 3.8.0 y Python 3.12. Se distribuye el script de intercambio. Para uso comercial, revisar las [condiciones de OpenSeesPy](https://openseespydoc.readthedocs.io/en/latest/) antes de integrar o distribuir el motor.

## Qué se verifica

- El control de resistencia utiliza las demandas y capacidades del [predimensionamiento de hormigón armado](tablero-lamina.md). Informa M/Mr, V/Vr y la razón gobernante de losa y vigas, incluyendo la interacción axial y el mínimo de armado. Se comparan también fuste, cabezal, cimentación y punzonamiento. El pico global es el máximo de esas razones, sin sumar máximos de elementos diferentes. El panel externo compara las envolventes del MEF con las capacidades de Lumora. El diseño previo incorpora también la parrilla, las comprobaciones simplificadas y el suplemento por torsión.
- Se conserva el indicador de la envolvente de todos los vehículos para el dimensionamiento original. La revisión adicional vuelve a resolver sobre la última malla un camión de tres ejes, un carril cada vez, tres ubicaciones transversales, ambos sentidos y tres ejes de referencia. Excluye tándem, carga distribuida y presencia simultánea. Se conserva la gravedad para evaluar el contacto. El factor de fatiga se aplica una vez al rango obtenido en servicio.
- Se usa un rango envolvente aproximado del acero de flexión con brazo 0,8 h y mitad del rango axial por cara. Para la losa de un metro se suma la envolvente de flexión a la de torsión. Los máximos pueden provenir de celdas o pasos distintos. Se calcula daño lineal D = pasos acumulados × ciclos por paso × (Δσ / Δσref)^m / Nref. Se contrasta por separado el rango admisible de proyecto. Se interpola la edad en que D llega a 1 dentro de cada año con crecimiento compuesto. El valor 120 expresa que se alcanzó el límite de proyección. La extrapolación no predice una fecha de fallo.
- Se repiten las dos últimas discretizaciones de posiciones del vehículo. El cambio máximo del daño por detalle debe respetar la tolerancia configurada. Se revisan equilibrio vertical, residuo de contacto, equilibrio de uniones, pérdida de apoyo y estado de la malla de resistencia. El campo `within` describe los controles internos. Una advertencia externa permanece separada. Se necesita evaluar la sensibilidad espacial específica del camión de fatiga y la incertidumbre del tránsito.
- OpenSees reconstruye la planta curva y esviada con ShellMITC4, seis grados de libertad, conexión excéntrica y dos franjas de viga elástica por alma. En el modo anterior a la transferencia los resortes verticales bilaterales de cada placa se concentran en cuatro puntos, dos estaciones de Gauss y dos ejes de franja. Se obtiene la respuesta de cada carga nodal unitaria, se comprueba su equilibrio y se superponen las huellas integradas. Los momentos de lámina se rotan al sistema global. El modelo es lineal. Una reacción de tracción requiere revisar el contacto. La comparación con vanos independientes suma los máximos de los vanos contiguos como envolvente conservadora.
- Se puede variar la discretización longitudinal y el número de subdivisiones en los voladizos. Se conservan los máximos M y Mxy, sus celdas y las dos discretizaciones externas. La comparación de mallas consecutivas evalúa sensibilidad numérica. El motor externo comparte las hipótesis de carga y la conversión aproximada a daño. No valida por sí solo la capacidad seccional, las pilas o los pilotes.

## Transferencia y cortes físicos

El indicador opcional `shell.review.transfer = 1` cambia la matriz de apoyo durante el dimensionamiento, el barrido de vehículos y la verificación del camión de fatiga. Los intercambios sin esta clave mantienen la formulación anterior. Se debe conservar la configuración, el ancho seleccionado y la lista de estaciones para contrastar dos mallas.

- Blender y Civil 3D proyectan el desplazamiento vertical de la lámina sobre una sección transversal plana del alma. Para un ancho b y una ordenada u relativa al centro se integra la traslación media y el giro 12 ∫ u w du / b³. Ambos se evalúan sobre el ancho de la placa. Los resortes devuelven la fuerza y el momento con la transpuesta de los mismos pesos. La regla de tres puntos por intervalo respeta las transiciones entre paneles Q9. Se conserva la ley unilateral en cada punto. Se supone rigidez transversal de la cara de asiento, sin discretizar el elastómero en 3D.
- OpenSees conserva dos franjas excéntricas por viga. Tres secciones longitudinales de cada placa y dos franjas definen seis desplazamientos. En cada una de las dos mitades se integra el apoyo por 2 × 2 puntos. La flexibilidad H del modelo de referencia permite resolver (I + H ΔK) u = H f. La diferencia de rigidez ΔK sustituye los resortes de referencia por la matriz distribuida. Las respuestas se recuperan con las cargas corregidas y se comprueba el equilibrio respecto de las cargas originales. El contraste es elástico bilateral. Si aparece tracción hay que revisar el contacto unilateral antes de interpretar resultados.
- Se comparan cinco cortes por alma y vano. Cada uno conserva longitud sobre el eje curvo y ancho del alma. Se recortan las intersecciones con cada lámina. En MITC4 se reconstruye el campo bilineal desde los cuatro puntos de Gauss, se gira al sistema global y se integra con el jacobiano de la planta curva y esviada. Se integran primero las respuestas con signo de cada carga. Se forman después las envolventes y rangos. El índice de daño utiliza el mismo brazo, acero, tráfico y curva S-N del control de la losa. Los dos máximos de una envolvente pueden corresponder a cargas distintas.
- Cada fila de `cuts` contiene inicio, fin, ordenada (m), T de viga (kN·m), Mxy de losa (kN·m/m), ΔT, ΔMxy, rango combinado de losa y daño D del camión específico. Las magnitudes T y Mxy corresponden a resistencia. El orden es vano, viga y corte. Las lecturas de los máximos puntuales se mantienen aparte.
- Se reconstruye la malla Q9 inmediatamente anterior a partir de sus subdivisiones. Se calculan de nuevo ambos trenes de carga con las mismas estaciones finales. El camión de fatiga también se contrasta entre las dos últimas discretizaciones vehiculares. El indicador de barrido de cortes compara los cuatro últimos campos de cada fila. Si se agota el barrido dirigido original sin dos pasos consecutivos estables se pueden añadir cuatro rondas, hasta 24 intervalos nuevos en total por ronda.
- En Lumora el filtro permite comparar cada magnitud por vano. Δ Q9 y Δ OS son cambios entre mallas de cada motor. Δ es la diferencia entre ambos motores. El denominador es el mayor valor absoluto del par, con piso de 10⁻¹². Una diferencia relativa grande cerca de cero se interpreta junto con el valor absoluto. En Blender cada objeto **MEF · Corte** conserva el rango de fatiga, daño y sensibilidad. Civil 3D incluye el daño en la guía y un resumen al ejecutar **LUMORARASANTE**.

## Piloto R1, alternativa 4 · referencia anterior 0.243

Se estudia el puente continuo de 16 m de longitud total y 9 m de ancho con tres vanos, seis vigas, radio de 75 m y esviaje de 12°. Se conservan cortes de 0,60 × 0,45 m y placas de 0,30 × 0,32 m. El control Q9 de 2.653 nudos alcanzó 104 intervalos por vano. En los dos últimos incrementos del barrido de resistencia la variación máxima fue de 2,38 % y 2,85 %. El control espacial con las mismas posiciones finales dio 0,0045 % y 0,3745 %. Se evaluaron 9.390 casos de resistencia y 5.634 del camión de fatiga por malla final. La mayor variación relativa en los 90 cortes Q9 fue del 0,00154 % entre las dos últimas mallas y del 3,01 % al cambiar la discretización de las posiciones del camión.

Con las mismas estaciones se comparó el modelo de tres vanos con ShellMITC4. Para cada par se muestra el mayor cambio relativo por magnitud en los 90 cortes, en porcentaje. Se fijaron 10 divisiones longitudinales de base. La primera columna indica las subdivisiones de cada voladizo. Los porcentajes se redondean a dos decimales.

| Mallas o motores | T | Mxy | ΔT | ΔMxy | ΔM | Daño D | Cambio de D puntual de losa |
|---|---:|---:|---:|---:|---:|---:|---:|
| 6 → 8 | 1,37 | 2,15 | 1,76 | 1,47 | 1,83 | 5,40 | 32,56 |
| 8 → 10 | 0,84 | 1,20 | 1,08 | 1,34 | 1,01 | 3,00 | 22,02 |
| 10 → 12 | 0,56 | 0,74 | 0,73 | 0,93 | 0,84 | 2,51 | 15,58 |
| Q9 frente a MITC4 con 12 | 50,83 | 64,43 | 48,49 | 66,31 | 35,59 | 73,27 | 33,28 |

Los 90 cortes integrados se estabilizaron en los dos últimos incrementos del voladizo al 5 %. La malla final externa tiene 1.599 nudos y no registró tracción en los apoyos. El máximo puntual de torsión de losa varió 3,03 % en resistencia y 1,56 % en rango de fatiga. Sin embargo, el rango de flexión sigue concentrándose en los últimos 0,15 m del extremo de X positiva junto a la viga exterior. El daño puntual a 50 años pasó de 0,07523 a 0,08911 en el modelo externo frente a 0,13355 en Q9. La relación demanda/capacidad interna máxima de 0,99912 en el primer fuste interior requiere revisar también el margen de resistencia.

**Contraste independiente pendiente.** El daño por corte difiere más del 10 % en las 90 posiciones y Mxy en 89. Para aislar la causa se debe contrastar la rigidez y excentricidad de las dos franjas con la sección integrada del alma, refinar en sentido longitudinal y transversal en los extremos y revisar allí la distribución de presiones. Mantener el máximo puntual y la discrepancia entre motores en la revisión aunque los promedios por corte se estabilicen. Las tolerancias del 5 % y del 10 % corresponden al estudio.

## Alcance normativo

La [NEVI-12, vol. 2A, §2A.204.6.3 (4)](https://www.mit.gob.ec/wp-content/uploads/downloads/2013/12/01-12-2013_Manual_NEVI-12_VOLUMEN_2A.pdf) trata el ancho de puentes y remite al marco AASHTO. Para la distribución en fatiga se consultó el [ejemplo LRFD de FHWA, paso 5.1](https://www.fhwa.dot.gov/bridge/lrfd/pscus051.cfm). La memoria del proyecto debe identificar la edición contractual AASHTO LRFD, las exigencias de NEVI-12 y de la autoridad vial, los estados límite y el detalle verificado. Los valores de ejemplo y tolerancias numéricas son hipótesis de estudio.

Quedan por validar el volumen 2B aplicable, las combinaciones completas de resistencia y fatiga, DC y DW separados, distribución por carriles y separaciones variables, esfuerzos concomitantes, categorías de detalle y límites del acero, fisuración, ciclos de tensión reales, conexiones y fatiga de apoyos y cimentaciones. La comprobación requiere revisión profesional antes de su uso en obra.
