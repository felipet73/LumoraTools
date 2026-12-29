# Resistencia y vida a fatiga del tablero · 0.242

## Uso

1. En el estudio de rasante, activa la lámina del puente, contacto, barrido vehicular y **Resistencia y vida a fatiga**. Mantén la malla Q9 y el submodelo cuando corresponda. El bloque opcional `shell.review` mantiene la lectura de intercambios anteriores.
2. Revisa las cargas, los factores, la rigidez fisurada y los apoyos. Indica el tránsito pesado diario del carril de diseño, el crecimiento anual como fracción, el horizonte y la curva S-N del detalle. El ejemplo usa 100 pasos diarios, crecimiento del 1 %, 50 años y 150 MPa a 2 millones de ciclos con exponente 3. La separación entre los ejes traseros del camión de fatiga es 9,144 m, el incremento dinámico es 0,15, el factor de fatiga es 1, se aplica un ciclo equivalente por paso y el límite ilustrativo de rango es 120 MPa. Sustituye estos valores por los contractuales y documenta la fuente. El factor 1 representa una prueba de servicio.
3. Recalcula en Blender. En **MEF · Lámina** consulta las propiedades personalizadas de resistencia, daño, vida, apoyos contiguos y estabilidad. En Civil 3D 2027 usa **LUMORARASANTE** sobre el intercambio. El complemento recalcula los resultados y muestra el resumen en la línea de comandos antes de crear el perfil. Los campos nuevos son informativos y mantienen la clasificación previa de alternativas.
4. En Lumora abre **Lámina y fatiga → Resistencia y vida a fatiga → Contraste independiente**. Descarga el caso. En un entorno de cálculo con NumPy y OpenSeesPy ejecuta desde LumoraTools una de las siguientes órdenes. Cada ejecución utiliza dos mallas y conserva el archivo de salida si ya existe.

```sh
python scripts/bridge_opensees.py Puente.json Resultado.json --divisions 10 --edges 8
python scripts/bridge_opensees.py Masas-R1.json Resultado-R1.json --alternative 4 --divisions 10 --edges 8
```

5. Importa el resultado en la misma alternativa. Se comprueban dimensiones, trayectoria, armado, cargas, controles de la curva, número de casos y suma de reacciones permanentes. Los resultados externos se consultan en memoria. Guarda el JSON junto con el caso y la revisión que lo originó. El umbral visual inicial del 10 % es editable. La diferencia de cada par usa como denominador el mayor valor absoluto. La coincidencia de los datos comprueba compatibilidad, no acredita la autoría del archivo.

El análisis externo se probó con OpenSeesPy 3.8.0 y Python 3.12. Se distribuye el script de intercambio. Para uso comercial, revisar las [condiciones de OpenSeesPy](https://openseespydoc.readthedocs.io/en/latest/) antes de integrar o distribuir el motor.

## Qué se verifica

- El control de resistencia utiliza las demandas y capacidades del [predimensionamiento de hormigón armado](tablero-lamina.md). Informa M/Mr, V/Vr y la razón gobernante de losa y vigas, incluyendo la interacción axial y el mínimo de armado. Se comparan también fuste, cabezal, cimentación y punzonamiento. El pico global es el máximo de esas razones, sin sumar máximos de elementos diferentes. El panel externo compara las envolventes del MEF con las capacidades de Lumora. El diseño previo incorpora también la parrilla, las comprobaciones simplificadas y el suplemento por torsión.
- Se conserva el indicador de la envolvente de todos los vehículos para el dimensionamiento original. La revisión adicional vuelve a resolver sobre la última malla un camión de tres ejes, un carril cada vez, tres ubicaciones transversales, ambos sentidos y tres ejes de referencia. Excluye tándem, carga distribuida y presencia simultánea. Se conserva la gravedad para evaluar el contacto. El factor de fatiga se aplica una vez al rango obtenido en servicio.
- Se usa un rango envolvente aproximado del acero de flexión con brazo 0,8 h y mitad del rango axial por cara. Para la losa de un metro se suma la envolvente de flexión a la de torsión. Los máximos pueden provenir de celdas o pasos distintos. Se calcula daño lineal D = pasos acumulados × ciclos por paso × (Δσ / Δσref)^m / Nref. Se contrasta por separado el rango admisible de proyecto. Se interpola la edad en que D llega a 1 dentro de cada año con crecimiento compuesto. El valor 120 expresa que se alcanzó el límite de proyección. La extrapolación no predice una fecha de fallo.
- Se repiten las dos últimas discretizaciones de posiciones del vehículo. El cambio máximo del daño por detalle debe respetar la tolerancia configurada. Se revisan equilibrio vertical, residuo de contacto, equilibrio de uniones, pérdida de apoyo y estado de la malla de resistencia. El campo `within` describe los controles internos. Una advertencia externa permanece separada. Se necesita evaluar la sensibilidad espacial específica del camión de fatiga y la incertidumbre del tránsito.
- OpenSees reconstruye la planta curva y esviada con ShellMITC4, seis grados de libertad, conexión excéntrica y dos franjas de viga elástica por alma. Los resortes verticales bilaterales de cada placa se concentran en cuatro puntos, dos estaciones de Gauss y dos ejes de franja. Se obtiene la respuesta de cada carga nodal unitaria, se comprueba su equilibrio y se superponen las huellas integradas. Los momentos de lámina se rotan al sistema global. El modelo es lineal. Una reacción de tracción requiere revisar el contacto. La comparación con vanos independientes suma los máximos de los vanos contiguos como envolvente conservadora.
- Se puede variar la discretización longitudinal y el número de subdivisiones en los voladizos. Se conservan los máximos M y Mxy, sus celdas y las dos discretizaciones externas. La comparación de mallas consecutivas evalúa sensibilidad numérica. El motor externo comparte las hipótesis de carga y la conversión aproximada a daño. No valida por sí solo la capacidad seccional, las pilas o los pilotes.

## Resultado del piloto R1, alternativa 4

Se reutilizó la solución [Q9 de 2 653 nudos](submodelo-q9.md) y se recalculó el armado de la sección elegida. El contraste independiente reconstruyó la superestructura con las mismas 7 230 acciones de resistencia y 4 338 de fatiga. Los dos complementos coinciden en el control interno. La máxima razón demanda/capacidad es 0,9991 en el primer fuste interior. La reserva es muy pequeña.

| Control | Lumora Q9 | OpenSees, 1 073 nudos | OpenSees, 1 221 nudos |
| --- | ---: | ---: | ---: |
| Daño de losa a 50 años | 0,14255 | 0,30844 | 0,11642 |
| Daño de vigas del vano 1 | 0,10909 | 0,09437 | 0,09438 |
| Daño de vigas del vano 2 | 0,06585 | 0,05816 | 0,05819 |
| Daño de vigas del vano 3 | 0,10753 | 0,09171 | 0,09173 |

**La revisión sigue abierta.** El cambio del daño de losa al pasar de seis a ocho divisiones del voladizo alcanza 62,25 %. Con una sola división se superaba D = 1. Los máximos se concentran cerca del primer apoyo exterior. La diferencia de reacciones entre Q9 y la última malla independiente llega a 0,211 %, mientras que el cortante y la torsión de las almas difieren hasta 21,27 % y 34,46 %. Revisar el ancho de transferencia, las presiones de contacto, la rigidez torsional y los promedios en cortes físicos comunes antes de aceptar el dimensionamiento. Ninguno de los valores aislados de vida de la losa sirve como pronóstico de obra.

## Alcance normativo

La [NEVI-12, vol. 2A, §2A.204.6.3 (4)](https://www.mit.gob.ec/wp-content/uploads/downloads/2013/12/01-12-2013_Manual_NEVI-12_VOLUMEN_2A.pdf) trata el ancho de puentes y remite al marco AASHTO. Para la distribución en fatiga se consultó el [ejemplo LRFD de FHWA, paso 5.1](https://www.fhwa.dot.gov/bridge/lrfd/pscus051.cfm). La memoria del proyecto debe identificar la edición contractual AASHTO LRFD, las exigencias de NEVI-12 y de la autoridad vial, los estados límite y el detalle verificado. Los valores de ejemplo y tolerancias numéricas son hipótesis de estudio.

Quedan por validar el volumen 2B aplicable, las combinaciones completas de resistencia y fatiga, DC y DW separados, distribución por carriles y separaciones variables, esfuerzos concomitantes, categorías de detalle y límites del acero, fisuración, ciclos de tensión reales, conexiones y fatiga de apoyos y cimentaciones. La comprobación requiere revisión profesional antes de su uso en obra.
