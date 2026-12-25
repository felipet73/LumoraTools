# Pórtico espacial en Blender 0.60

El cálculo se ejecuta en Blender con el NumPy que incluye Blender. Las aplicaciones externas son opcionales. El objetivo es comprobar cómo llegan las acciones de las losas a las vigas, columnas y apoyos. El estudio es preliminar. Requiere validación por el responsable estructural y no autoriza construcción.

## De la escena al cálculo

1. Guarda una copia del proyecto y comprueba su escala. En **Datos BIM** asigna o confirma IfcBeam, IfcColumn, IfcSlab e IfcFooting. Revisa especialmente las clases inferidas por nombre. Usa una malla rectangular maciza por pieza, con su eje Z local vertical. Se admiten edificios girados alrededor de Z si todas las piezas comparten la misma retícula ortogonal.
2. En modo Objeto abre **Vista 3D → N → Lumora → Estructuras · NEC y ACI → Pórtico**. Se procesan las mallas de toda la escena, incluso las ocultas. Selecciona una para cambiar su aporte o marcar **Excluir del pórtico**. Revisa el inventario y las clases de las piezas ausentes. Una escalera o un muro necesita una hipótesis de cargas explícita. Si contribuye a la rigidez, usa un modelo que lo incluya.
3. Verifica f’c, peso específico, inercias efectivas de vigas y columnas y cargas de losa. Los datos de material y cargas por pieza se comparten con **Pieza**. Elige **Manual** y quita las cargas superficiales de columnas y vigas para evitar duplicarlas. Aplica D adicional y L, cubierta, granizo y lluvia en kN/m² a la losa. Cada viga admite D lineal adicional en kN/m. Las columnas reciben D vertical en kN y viento WX y WY con signo en kN en el extremo superior de la malla. Para indicar acciones en cada planta divide la columna por niveles.
4. En **Apoyo inferior**, el contacto con una zapata supone empotramiento por defecto. Se puede cambiar en la zapata o en la columna. Prevalece la elección explícita de la columna. Una articulación restringe las tres traslaciones. **Sin apoyo** conserva la unión a las otras barras. La opción de empotrar bases sin zapata solo actúa en la cota mínima y genera avisos.
5. Decide si se puede idealizar **un único diafragma rígido por cota**. Está desactivado inicialmente. Para sismo equivalente define zona, suelo, región, importancia y parámetros por dirección según el proyecto. Justifica el espectro de sitio y los factores de reducción e irregularidad. El sistema elegido para estimar el período no añade muros ni otros elementos al modelo.
6. Pulsa **1 · Generar y revisar**. Comprueba la orientación de X, la escala y la posición de cada nudo y apoyo. Revisa todas las piezas excluidas. La tolerancia inicial es 10 mm. Los ejes se ven en turquesa, los nudos en amarillo y los apoyos en naranja. Las zonas azules y violetas indican el reparto de losa hacia las dos direcciones de vigas. Una sola conexión equivocada puede alterar todo el resultado.
7. Pulsa **2 · Calcular edificio** y selecciona una columna, viga, losa o zapata. Consulta las acciones y el caso que gobierna cada extremo de la envolvente en **Memoria del edificio**. Para ver los desplazamientos elige una acción y su ampliación. Las líneas naranjas unen posiciones nodales desplazadas mediante segmentos rectos. La flecha dentro de la luz requiere otra verificación.
8. Guarda el archivo .blend. Los resultados se guardan con la escena. Si la geometría o los datos relevantes cambian, vuelve a generar, revisar y calcular antes de exportar. Conserva el cálculo anterior en otra versión si deseas comparar revisiones.

## Modelo y controles

- Hasta 800 piezas y 400 nudos. Los cruces y encuentros en T dividen los ejes en barras. Se aproxima el extremo que toca una cara hasta el eje del apoyo y se toma la cara superior de la losa como cota de la viga. Comprueba los ajustes en la memoria. Se detiene ante ambigüedades, ejes superpuestos, falta de apoyos, conjuntos desconectados o inestabilidad numérica.
- Cada losa se subdivide por líneas continuas de apoyo. Con cuatro bordes y relación de lados hasta 2 se reparten las áreas a 45°. En los demás paños se busca un par de apoyos opuestos continuos, con preferencia por la luz corta. Se puede elegir dirección X, Y o dos direcciones. El reparto conserva el área real aunque se ajusten bordes al eje. Revisa los voladizos. Para encuentros parciales divide la losa manualmente.
- El peso propio se obtiene una vez por volumen, dando prioridad a losas, luego columnas y finalmente vigas. El volumen neto de cada barra física se reparte en su longitud analítica. La zapata representa un apoyo. Añade su peso y las acciones de suelo al verificar las cimentaciones.
- Rigidez elástica espacial de primer orden, seis grados de libertad por nudo, uniones rígidas, flexión Euler–Bernoulli, extensión axial y torsión de Saint-Venant. Hormigón de peso normal, f’c entre 21 y 55 MPa, E = 4700 √f’c en MPa, ν = 0,20. La inercia de flexión parte de la sección bruta. Elige los modificadores de rigidez según corresponda.
- Se integran cargas lineales por tramos con tres puntos de Gauss. Se comprueba el equilibrio global y por barra. La envolvente incluye extremos, cambios de tramo y momentos extremos interiores. N es positivo en tracción. El eje local x va de i a j. En vigas z es vertical hacia arriba. En columnas y coincide con Y del edificio y z apunta hacia −X. Las acciones de extremo sobre la barra difieren en signo de los esfuerzos internos en la cara inicial.
- Las ramas gravitatorias y laterales se detallan por coeficiente en la memoria. Se evalúan sentidos independientes de viento y sismo. El viento es un dato nodal manual. Las fuerzas sísmicas estáticas parten de Ta y de los pesos nodales por cota, con 25 % de L de bodegas. La parte del peso asignada directamente a los apoyos queda fuera de la masa móvil. Se distribuye la fuerza por peso en los nudos del piso. La deriva indicada usa 0,75 R y el desplazamiento medio ponderado. Revisa bordes y torsión por separado.
- El diafragma opcional compatibiliza traslaciones horizontales con giro de cuerpo rígido en planta. Los giros propios de las barras quedan libres respecto al giro del diafragma. Las losas aportan cargas, sin elementos de placa. Quedan fuera muros resistentes, arriostramientos inclinados, conexiones semirrígidas, zonas rígidas de nudo, interacción suelo-estructura, solución geométricamente no lineal, plasticidad, torsión accidental, combinación ortogonal o vertical y análisis modal espacial.
- La memoria HTML muestra la estabilidad P-Delta por piso. La revisión de acero usa amplificación simplificada de esfuerzos laterales y curvatura local para [columnas y redimensionamiento](expediente-estructural.md). El contraste con ETABS, SAP2000 y OpenSees conserva el cálculo lineal de primer orden.
- **Edificio** mantiene su cálculo de pisos con rigideces manuales y comparación modal simplificada. **Pieza** mantiene el predimensionamiento independiente. Las envolventes del pórtico se revisan antes de usarlas en diseño. Consulta [criterios y referencias NEC 2015 y ACI 318S-14](estructuras.md) y confirma las ediciones aplicables.

## Intercambio y contraste

| Salida | Qué contiene | Qué comprobar |
| --- | --- | --- |
| IFC4 físico y analítico | Prismas estructurales y relaciones entre elementos físicos, IfcStructuralAnalysisModel, barras, nudos, apoyos, casos activos, acciones y reacciones. Fuerzas en N y longitudes en m. | La compatibilidad con entidades analíticas depende del receptor. El IFC habitual y los flujos de autoría con Revit, AutoCAD y Autodesk siguen disponibles por separado. |
| Datos abiertos · JSON | Entradas, ejes, propiedades, polígonos, resultados, combinaciones y comparación. | La revisión identifica los datos de cálculo. Los índices del JSON empiezan en cero. |
| ZIP | IFC4, memoria HTML, JSON completo y de intercambio, CSV de nudos, barras y acciones, dos scripts opcionales y LEEME.txt. | En CSV la numeración empieza en uno. Para otros programas conserva los identificadores estables y revisa unidades, ejes locales y signos. |

Para **Tekla Structures** utiliza el IFC4 como modelo de referencia. Comprueba la geometría, las unidades, los ejes y el reconocimiento de objetos en la versión de destino. La transferencia de detalles de taller, componentes nativos, uniones y resultados a través de Tekla Open API queda pendiente. El paquete CSI se genera desde el pórtico analítico de edificación. El detalle de anclajes del estudio independiente de acero 3D se documenta en su propia memoria.

Para **OpenSees** extrae el ZIP en una carpeta de confianza, revisa los scripts e instala OpenSeesPy en un Python externo compatible. Ejecuta en un proceso nuevo.

```sh
python -m pip install openseespy
python frame_opensees.py
```

Se recalculan rigideces y respuestas a partir de las secciones, nudos y cargas intercambiados. Las fuerzas puntuales de integración representan las cargas variables para comprobar desplazamientos y reacciones. Usa las cargas originales para diagramas internos.

Para **ETABS o SAP2000** el conector de [CSI OAPI](https://www.csiamerica.com/developer) es experimental. Requiere Windows, Python de 64 bits con comtypes y la aplicación licenciada con su API registrada. Revisa el archivo generado sin resolver antes de usar la opción de análisis. Cada ejecución crea un proyecto nuevo en una instancia independiente. Ejemplos de comandos alternativos en la carpeta extraída.

```powershell
python -m pip install comtypes
python frame_csi.py ETABS
python frame_csi.py SAP2000
python frame_csi.py ETABS --resolver
```

Comprueba especialmente las zonas rígidas, el cortante, las propiedades de torsión, los diafragmas, los ejes y el peso propio. Las cargas permanentes ya incorporan el peso. El conector se probó contra interfaces simuladas. Falta ensayarlo con las versiones instaladas de CSI.

En Blender pulsa **Comparar resultados externos** y abre el archivo OpenSees-*.json o resultados.json de CSI. El panel muestra diferencias máximas por unidad y la memoria permite consultar el detalle. El cálculo local se conserva por separado. Para otros programas prepara un JSON de acuerdo con LEEME.txt. Usa la misma revisión, identificadores y casos simples. Se aceptan desplazamientos y giros en m y rad y reacciones de apoyo en kN y kN·m, en ejes del edificio. Una coincidencia numérica solo contrasta los datos y las hipótesis comunes.

## Ejemplo reproducible

Desde la raíz del repositorio ejecuta las pruebas con NumPy e IfcOpenShell instalados. La segunda prueba requiere Blender. La tercera requiere OpenSeesPy.

```sh
python -m unittest discover -s tests -p test_frame.py
blender -b --factory-startup --python-exit-code 1 --python tests/check_blender_frame.py
python tests/check_frame_opensees.py
```

Define FRAME_DEMO con la ruta de una carpeta vacía existente para guardar el ejemplo durante la prueba de Blender. El edificio tiene dos plantas de 12 × 4 m, seis zapatas, seis columnas continuas, 18 nudos y 26 barras. La superficie total es 96 m² y L suma 192 kN. El ejemplo utiliza datos ilustrativos de emplazamiento, viento y rigidez. Sustitúyelos por los del proyecto.

## Integraciones de LumoraNet y licencias de CSI

En **Aplicaciones → Integraciones → BIM**, abre ETABS o SAP2000. Hay dos flujos independientes.

- **Cálculo con Lumora** permite a la administración de la empresa solicitar una cotización y elegir un expediente openBIM con IFC o tradicional con planos y memoria en PDF. La solicitud incluye los datos del formulario. La transferencia de modelos al especialista, el contrato, la firma y la gestión municipal se acuerdan aparte.
- **Usar mi licencia** permite indicar si es propia o asignada por la empresa. El inicio de sesión y el derecho de uso se gestionan en el producto de CSI. Para usar el vínculo local abre Blender, copia el código temporal del panel Lumora en la casilla de vínculo y pulsa **Comprobar Blender y API**. Se consulta el registro de la API en Windows sin iniciar el producto. El registro no acredita una licencia activa.
- Con el pórtico calculado, descarga el IFC, la memoria HTML para imprimir a PDF o el ZIP local. Ejecuta el conector de escritorio en el equipo autorizado. Selecciona el archivo resultados.json del producto correcto para comparar y guarda el .blend. La comparación requiere la misma revisión. Los comandos web solo transfieren datos. El usuario decide cuándo iniciar el programa externo.

[CSI Developer Network](https://www.csiamerica.com/developer/csidn) indica que la API se incluye con una licencia del producto. La suscripción de soporte a desarrolladores se gestiona aparte. Revisa el [contrato de software de CSI](https://www.csiamerica.com/legal/software-license-agreement), en particular las secciones 2 y 4, el país y los usuarios concurrentes autorizados. Las claves y las sesiones pertenecen al titular. Las licencias estándar no habilitan la reventa ni el acceso indirecto compartido. Para un servicio profesional confirma con CSI las condiciones aplicables al titular, al personal que utiliza el producto y a los entregables.
