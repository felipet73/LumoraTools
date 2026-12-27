# Lumora dentro de Tekla Structures y ETABS

Versión experimental para Windows x64. Los comandos se ejecutan dentro de la aplicación que tiene abierto el modelo. El intercambio de la selección es local, con un vínculo por equipo o archivos JSON. No requiere subir el proyecto, entregar credenciales, ejecutar scripts del modelo ni conectar con la nube. Cada aplicación necesita su propia instalación y licencia.

## Tekla Structures 2025

1. Con Tekla cerrado, coloca `LumoraTekla.dll` en una subcarpeta `Lumora` del directorio de extensiones de tu instalación, por ejemplo `C:\ProgramData\Trimble\Tekla Structures\2025.0\Environments\common\extensions\Lumora`. Comprueba la ruta de extensiones registrada en el entorno o la configuración de la empresa.
2. Abre una copia de prueba del modelo. En **Aplicaciones y componentes** busca **LumoraBlender** y abre su cuadro de diálogo. Es un complemento de intercambio independiente de los objetos de entrada.
3. Selecciona piezas rectas de tipo Beam, incluidas columnas. Se lee la línea central de cada pieza en el plano de trabajo activo y se devuelve al sistema global. Se rechazan polivigas, curvas con más de dos puntos y selecciones mixtas.
4. Para retirarlo, cierra Tekla y elimina solo la DLL del complemento.

El proyecto apunta a .NET Framework 4.8 y Tekla Open API 2025. En Windows con el SDK de .NET, compila desde LumoraTools mediante `dotnet build structures/Tekla/LumoraTekla.csproj -c Release`. El resultado está en `structures/Tekla/bin/Release/net48`. Distribuye únicamente la DLL de Lumora. Prueba el giro del perfil con las plantillas de perfiles de la empresa, en particular si faltan atributos de informe.

[Centro de desarrollo de Tekla Structures](https://developer.tekla.com/tekla-structures)

## ETABS 22

1. Guarda una copia del modelo y abre **Tools → Add/Show Plugins**. En **Plugin Path** selecciona `LumoraETABS.dll`, comprueba el estado **OK** y usa **Add**.
2. Selecciona objetos **Frame** y entra en **Tools → Lumora · Intercambio de barras con Blender**. Cierra el diálogo al terminar para devolver el control a ETABS. Se utiliza el modelo activo y se mantienen sus unidades.
3. Para retirar el complemento, selecciónalo en **Add/Show Plugins** y usa **Delete**.

La DLL está dirigida a la API .NET 8 de ETABS 22.6. Compila con la biblioteca del programa instalado si hay diferencias de versión.

```powershell
dotnet build structures/ETABS/LumoraETABS.csproj -c Release "-p:EtabsApi=C:\Program Files\Computers and Structures\ETABS 22\ETABSv1.dll"
```

El resultado está en `structures/ETABS/bin/Release/net8.0-windows`. No copies ETABSv1.dll desde otro equipo. Se conserva el flujo separado de cálculo con `frame_csi.py` para los pórticos analíticos de Lumora.

[Instalación de complementos en ETABS](https://docs.csiamerica.com/help-files/etabs/Menus/Tools/Add_Show_Plugins.htm)

## Sincronizar barras con Blender 0.85

1. Trabaja con copias de prueba. En el equipo de los complementos abre la escena original en modo Objeto. Coloca el cursor 3D donde quieras el primer nudo. En **N → Lumora** inicia el vínculo y copia el código. Funciona en la dirección local 127.0.0.1. El código es temporal y permite operar sobre la escena. Mantenlo privado y cierra el vínculo al terminar.
2. Selecciona hasta 500 barras en el programa de origen. Pega el código en su complemento y pulsa **Comparar selección con Blender**. El último lote sustituye al anterior. Se identifican por programa, huella de la ruta local y GUID. Una copia en otra ruta se trata como otro modelo. Mantén el sistema de coordenadas, las unidades de Blender y la ruta del original. Las importaciones JSON anteriores son independientes. Usa una escena limpia para iniciar el vínculo.
3. Selecciona filas con Ctrl o Mayús y elige **Aplicar filas en Blender**. Se crean las nuevas y se actualizan las vinculadas por ID conservando el objeto, sus propiedades ajenas al vínculo y sus materiales locales. Si ambas versiones cambiaron, revisa ambas versiones antes de confirmar la dirección. **Confirmar par** guarda una referencia cuando ambos lados ya coinciden. Guarda el .blend para conservar esta referencia. Un ID repetido bloquea el lote. Los cambios de malla o transformaciones incompatibles bloquean la fila. La ausencia de una barra en la selección nunca solicita borrarla.
4. En **LumoraNet → Integraciones → ETABS → Usar mi licencia**, vincula Blender con el mismo código y pulsa **Revisar selección**. Filtra, marca filas y recibe la instantánea en Blender o traslada barras en milímetros. Si cambió el modelo de origen, vuelve a comparar en su complemento antes de recibir. La revisión del navegador se basa en el último lote recibido. Un responsable del contexto puede registrar voluntariamente el origen, tipo de operación y cantidades. El registro es una declaración del usuario y carece de valor de certificación.
5. Para devolver geometría, desplaza la barra vinculada o modifica su longitud sobre su eje local X en Blender. En el programa original selecciona las mismas barras, vuelve a comparar y pulsa **Aplicar barras en Tekla** o **Aplicar barras en ETABS**. Se revisan los datos actuales, la revisión de Blender y la compatibilidad de la dirección. Se admiten traslaciones y longitudes sin giro. Los nudos nuevos, uniones, placas y resultados requieren edición propia del programa. Se intenta reponer los datos afectados si falla la escritura. No hay una transacción común. Si falla la reversión, vuelve a la copia de prueba. Revisa conexiones y vuelve a calcular antes de guardar.
6. Para pasar una posición de Tekla a ETABS o viceversa, recibe ambos lotes en la escena. Selecciona las dos barras vinculadas y deja activa en último lugar la que tiene la posición deseada. Pulsa **Pórtico 3D → Copiar posición entre Tekla y ETABS**. Se usan coordenadas globales de origen, independientemente del cursor. Los dos modelos deben compartir la referencia espacial. La operación solo traslada una barra paralela de igual longitud cuyo destino está sin editar. Confirma después en el complemento del destino.

**Tekla** modifica extremos de Beam en el plano de trabajo vigente. **ETABS** exige un modelo editable y cambia la conectividad a nudos ya existentes, únicos dentro de 0,05 mm. Se rechazan barras coincidentes y modelos bloqueados. Revisa los posibles nudos huérfanos, apoyos y asignaciones antes de aceptar el resultado. Ninguna biblioteca del fabricante se incluye en la descarga.

## Asignaciones estructurales

Usa los dos complementos 0.85 y guarda una copia. **Comparar selección con Blender** recoge la selección y las combinaciones compatibles del modelo. Las listas parciales sirven para editar asignaciones existentes. No representan todas las acciones del proyecto ni alimentan automáticamente el cálculo del pórtico.

- **Perfil y material.** Incluye en la selección nativa las barras destino y la barra que tiene la asignación deseada. Tras recibirlas, activa la de referencia en último lugar en Blender y usa **Pórtico 3D → Editar barras vinculadas**. También puedes elegir la referencia y marcar los destinos en LumoraNet. El perfil I se reconstruye a partir de cuatro dimensiones. El grado se guarda separado del acabado visual. En ETABS, el cambio de perfil incluye el material efectivo y su posible sustitución. Se excluyen las listas automáticas y los ejes avanzados. Aplica los cambios de eje por separado.
- **Entre aplicaciones.** Recibe ambos modelos y vuelve a comparar en destino incluyendo un perfil de referencia. Selecciona las barras destino en Blender y deja activa la barra del otro programa. **Copiar perfil** busca una referencia inequívoca con el mismo nombre de material y dimensiones I dentro de 0,001 mm. **Copiar material** requiere coincidencia de nombre. En Tekla se asignan por separado. Revisa siempre los grados, unidades, orientación y catálogo. El nombre coincidente por sí solo no garantiza propiedades físicas equivalentes.
- **Cargas.** En Blender selecciona una barra y entra en **Editar barras vinculadas → Carga uniforme**. En LumoraNet marca las barras y elige **Cambiar carga uniforme**. Se permiten magnitudes finitas distintas de cero, hasta 64 cargas por barra. En ETABS se admite una sola fuerza distribuida uniforme por patrón, sobre toda la barra, en gravedad G o Z global, expresada en kN/m. Se omite el patrón completo si contiene otras distribuciones. Tekla admite LoadLine uniforme unida a la barra por FatherId, con grupo y un solo componente local de P1. Conserva sus unidades y sentido nativos. No se presupone equivalencia entre componentes locales y globales de dos programas.
- **Devolver.** Compara de nuevo en el programa de origen, revisa las filas y confirma **Aplicar barras**. La selección de origen debe seguir incluyendo las referencias de perfil o material. Se releen las asignaciones confirmadas. La recuperación ante errores es de mejor esfuerzo y puede requerir reabrir la copia.

## Factores de combinación del modelo

1. En ETABS usa **Comparar selección con Blender → Factores → Blender**. Se incluyen sumas lineales existentes compuestas exclusivamente de casos estáticos lineales, hasta 1000 términos únicos entre todas. Se excluyen las envolventes, combinaciones anidadas y casos dinámicos. En Tekla inicia la referencia incluso si está vacía.
2. En LumoraNet abre **Revisar selección → Combinaciones del modelo**. Compara las listas, elige un caso y actualiza su factor distinto de cero (valor absoluto hasta 100). Para reutilizar otra lista, selecciona un modelo del mismo .blend y revisa las entradas antes de copiarlas. Deben coincidir todos los nombres de combinaciones y casos salvo al iniciar una referencia vacía de Tekla. Comprueba que los casos sean físicamente equivalentes. Guarda el .blend.
3. Compara de nuevo en el complemento de destino y confirma por separado el antes y después de **todo el modelo**. ETABS actualiza factores mediante RespCombo.SetCaseList en una copia desbloqueada, manteniendo los casos existentes. En **Tekla Structures 2025** se conserva una referencia de proyecto en la propiedad dinámica LUMORA_LINEAR_V1. Esta propiedad carece de efecto en el cálculo de Tekla. Si la instalación rechaza o trunca el registro, revisa la reversión. Confirma y recalcula en el programa de análisis antes de usar resultados.

## Ida y selección de vuelta por JSON

1. Usa **Guardar selección JSON**. El archivo contiene entre 1 y 5000 barras, hasta 8 MiB, con nombre del modelo, identificadores, ejes globales en milímetros, perfil y material cuando está disponible.
2. En Blender 4.2 o posterior instala Lumora 0.85. En **N → Lumora → Estructuras → Acero → Pórtico 3D → Tekla Structures · ETABS** abre **Importar barras JSON**. Para coordenadas geográficas grandes, activa **Primer nudo en el cursor 3D**. Se crea una colección por importación.
3. Se modelan perfiles I simétricos idealizados cuando hay dimensiones y orientación. Las demás barras quedan como ejes de referencia. ETABS aporta el eje entre nudos. No se transfieren excentricidades de inserción, recortes, uniones, liberaciones, combinaciones ni resultados. Verifica orientación, grado del acero y condiciones de apoyo antes de usar perfiles ortogonales en el cálculo de Blender.
4. En Blender selecciona un subconjunto y pulsa **Localizar selección en origen**. Guarda otro JSON. El botón equivalente dentro de Tekla o ETABS comprueba aplicación, nombre de modelo, identificador, perfil y extremos originales con tolerancia de 0,1 mm antes de seleccionar. Una copia idéntica del proyecto puede conservar esos mismos identificadores. La selección de vuelta utiliza los datos originales incluso si editaste los objetos de Blender. No escribe geometría en el modelo de origen.

## Comprobación

Desde la raíz, con .NET 10 y Blender en el PATH, ejecuta en PowerShell los siguientes comandos. Las pruebas generan y vuelven a leer dos paquetes de ejemplo. En los programas de escritorio comprueba además la carga del diálogo, una selección con perfiles girados, una barra desplazada entre exportación y retorno y el cierre sin cambios en el modelo.

```powershell
$env:MEMBER_DEMO = (New-Item -ItemType Directory -Force dist/members).FullName
dotnet run --project structures/Tests -- $env:MEMBER_DEMO
blender -b --factory-startup --python-exit-code 1 -P tests/check_blender_members.py
dotnet run --project structures/Tests -- $env:MEMBER_DEMO $env:MEMBER_DEMO
```

## Esfuerzos por estación

1. Instala las tres herramientas de la versión 0.85. Si ya tienes las barras en Blender, vuelve a ejecutar **Comparar selección con Blender** al iniciar una sesión. Resuelve las diferencias de barras y combinaciones. Guarda una copia y recalcula los modelos afectados.
2. En ETABS calcula, conserva el modelo bloqueado y selecciona los casos o las combinaciones de salida. El complemento lee `FrameForce` por objeto. En Tekla se requieren resultados de análisis ya asociados a las piezas. Se usa `Tekla.Structures.Analysis` de la misma instalación. Se leen las componentes disponibles en inicio, centro y fin con caso identificado. Se excluyen posiciones ambiguas. Los campos vacíos indican componentes ausentes.
3. En la tabla del complemento selecciona de una a 50 barras **sin cambios**. Pulsa **Comparar esfuerzos**. Hay un máximo de 5000 estaciones por lectura. Revisa el modelo, el caso, el paso, la posición x/L medida desde el inicio de la barra y el vector N, Vy, Vz, T, My, Mz. Las fuerzas están en kN y los momentos en kN·m. Las filas conservan la convención de signos y ejes de cada origen. En ETABS el paso incluye el elemento de análisis, su estación local y el ordinal de salida para distinguir discontinuidades.
4. Confirma el reemplazo de la última lectura de esas barras en Blender. Al confirmar, se consultan de nuevo la selección y los resultados. Guarda el .blend. **Ver resultados de Blender y otros modelos** lee lo guardado sin iniciar análisis ni escribir en las bases de resultados nativas. En Tekla insertar resultados podría eliminar los anteriores de la pieza.
5. En Blender selecciona las barras vinculadas y pulsa **Comparar esfuerzos por estación**. En LumoraNet abre la integración de ETABS y elige **Revisar selección → Comparar esfuerzos → Consultar esfuerzos**. Filtra por caso o barra. En Blender se incluye el vector concurrente que gobierna la interacción H1 del último pórtico espacial vigente, con compresión positiva. Debe coincidir el sentido del eje. Las cargas del cálculo local son las configuradas en el pórtico. Verifica que las hipótesis sean equivalentes.

Las referencias del otro programa en la misma escena se vinculan por extremos globales dirigidos (0,05 mm), normal de la sección, dimensiones y material coincidentes. Revisa siempre el modelo de procedencia. Las coincidencias múltiples dentro del mismo modelo se omiten. Se necesita una nueva lectura tras recalcular o cambiar hipótesis en origen. El vínculo no puede detectar cambios externos de apoyos, malla o diafragmas en una sesión cerrada. El .blend conserva las lecturas localmente. Compartirlo también comparte esos datos.

## Pórtico de Blender · revisión entre motores desde 0.178

1. Calcula en **Lumora → Estructuras → Pórtico**. Revisa los apoyos y los ejes. Exporta el ZIP del mismo cálculo desde Blender o desde la integración de ETABS o SAP2000 en LumoraNet. Extrae el paquete en una carpeta de confianza. Revisa los scripts.
2. Ejecuta `python frame_opensees.py` con OpenSeesPy fuera de Blender. Para CSI utiliza Windows, la licencia correspondiente, Python de 64 bits y comtypes. Ejecuta `python frame_csi.py ETABS --resolver` o su variante SAP2000. El puente crea un proyecto independiente. Conserva los archivos de entrada y cada JSON.
3. En **Comparar resultados externos** importa los JSON de la misma revisión en cualquier orden. También puedes usar los dos selectores en LumoraNet. Cada motor sustituye su lectura previa. Guarda el .blend. Las lecturas antiguas de solo nudos pueden importarse de nuevo y sus estaciones permanecerán pendientes.
4. Revisa la memoria HTML. Elige los motores A y B, el caso, la magnitud y el estado. Pulsa una barra para localizarla. Exporta de nuevo el ZIP para obtener `comparacion.csv`. La revisión no cambia el dimensionamiento. Conserva la versión de cada motor, hipótesis, discrepancias y resolución del responsable técnico.

### Convenciones y límites

- Pórticos ortogonales elásticos. Ejes de planta X e Y y vertical Z. Las vigas usan z local hacia arriba. En columna positiva los ejes locales son Z, Y, −X. Cortes en x/L de 0, 0,5 y 1, cara positiva, en el orden N, Vy, Vz, T, My, Mz. En el extremo inicial se invierte la acción de extremo. El centro se recupera por equilibrio de cargas distribuidas desde lados opuestos en Blender y OpenSees. CSI consulta la estación directamente con offsets nulos. Una discontinuidad o una estación ausente queda pendiente. Verifica signos y ejes predeterminados en tu versión de CSI.
- Casos básicos activos y servicio D+L por superposición de registros completos. Deriva firmada por diferencia de traslaciones medias ponderadas por peso entre plantas, dividida por la altura, sin amplificación. Se requiere una base común. Las combinaciones de diseño del ZIP requieren revisión aparte.
- Hasta 24 nudos libres con masa, se resuelven cargas unitarias horizontales. **Excluye los casos LM_FLEX del diseño**. Se usan masas nodales de peso sísmico dividido por 9,80665 m/s², sin inercia vertical ni rotacional propia. A partir de la flexibilidad C de cada motor, Blender obtiene hasta seis períodos (2π√λ) de los autovalores positivos de √M C √M. Se comprueba reciprocidad y se omiten modos nulos del diafragma. Desde 0.179 la asociación se hace por forma, con revisión de los períodos cercanos. No reemplaza un análisis dinámico reglamentario.
- Se muestra B menos A. Por defecto se admite el 1 % del mayor valor absoluto más un margen de 0,01 mm, 0,01 mrad, 0,01 kN, 0,01 kN·m, 10 ppm de deriva o 1 ms según la variable. Ajusta las tolerancias antes de importar o recalcular. Son criterios de diagnóstico configurables. Un acuerdo numérico entre motores no certifica seguridad ni cumplimiento normativo.
- Para reproducir las referencias ejecuta `python tests/check_frame_opensees.py` con NumPy y OpenSeesPy. Para generar el edificio de dos pisos define `FRAME_DEMO` como directorio existente y ejecuta `blender -b --factory-startup --python-exit-code 1 -P tests/check_blender_frame.py`. El JSON de prueba local solo contiene una reacción.

### Homologación lineal · 0.179

1. En **Pórtico**, selecciona una viga o columna. Define los dos brazos transversales en mm en el sistema local. Los dos extremos tienen el mismo desplazamiento. I es el extremo de menor coordenada del eje de planta o el inferior de una columna. Los interruptores My y Mz liberan solo los momentos elegidos en los extremos físicos, conservando la continuidad interna en las divisiones analíticas. Evita mecanismos. La excentricidad analítica no desplaza la geometría BIM.
2. Para una losa rectangular activa **Membrana Q4 en el plano**. Se usa un cuadrilátero de tensión plana por paño entre cuatro nudos, con módulo del hormigón de la losa. Divide los paños con nudos intermedios. Para estudiar la flexibilidad horizontal desactiva el diafragma rígido. El reparto tributario gravitatorio sigue activo una sola vez. Esta opción no calcula flexión transversal de placa.
3. Marca los muros de corte, calcula el pórtico con sismo y usa **Hormigón armado → Elementos finitos → Calcular edificio con membranas**. Con el estudio MEF activo el intercambio emplea su última malla, incluyendo vanos, dinteles y vínculos. Sin estudio se usan barras brutas de referencia. Recalcula los estudios anteriores a 0.179. Comprueba que la malla esté refinada y sea apropiada antes de interpretar los resultados.
4. Exporta el ZIP de esta revisión. Conserva los tres scripts juntos e instala NumPy además de las dependencias del motor. Las membranas requieren `--resolver` en CSI. El modelo CSI se crea aparte y solo se debe usar para esta comparación. Si cambia la geometría, las cargas, las conexiones o el mallado vuelve a exportar y resolver. El IFC conserva el modelo de intercambio geométrico, las rigideces y liberaciones para los scripts viajan en `frame.json`.
5. Importa los resultados de cada motor. Revisa **Superficies y conexiones**, el filtro de losas y muros y la superposición de formas por planta en la memoria HTML. Guarda el .blend y vuelve a exportar para obtener `conexiones.csv`, `formas.csv` y `comparacion.csv`.

**Qué se está contrastando.** Se ensambla la membrana en Blender y se intercambia su subestructura condensada. Cada motor externo obtiene la flexibilidad C de su propio pórtico por cargas unitarias, hasta 192 grados de libertad de interfaz y sondeo combinados. En cada caso lineal se resuelve `(I + ΔK C) q = f − ΔK u₀`. Para el muro se resta la rigidez de referencia en su plano y se ajusta la rigidez débil por volumen neto. La segunda solución aplica q en los nudos y contrasta los desplazamientos recuperados. Las fuerzas de interfaz se derivan de cada respuesta con la misma membrana. El muro informa fuerza horizontal sobre su eje, vertical y momento sobre el eje transversal positivo. El paño de losa informa Fx y Fy. El peso de los vanos se descuenta en el cálculo neto.

Las superficies son **subestructuras compartidas**. En el archivo CSI quedan fuerzas equivalentes por caso. No hay láminas nativas independientes ni compatibilidad de esas cargas con cambios posteriores, análisis no lineal o diseño automático. Excluye los casos auxiliares LM_FLEX del diseño. El contraste requiere un pórtico base estable. Las rótulas y brazos se representan mediante nudos enlazados en OpenSees y liberaciones e inserción de sección en CSI. Verifica en tu versión de CSI la transformación de rigidez, orientación de signos, propiedades de cortante y torsión, y combinaciones.

**Formas XY.** Para hasta seis modos se maximiza la suma del criterio de correlación modal MAC ponderado por masa frente a Blender. Es invariante ante escala y cambio de signo. El mínimo predeterminado de 0,90 es configurable. Si los períodos difieren en un 0,5 % o menos se informa el menor coseno principal al cuadrado de los dos subespacios cuando son compatibles. Las parejas ambiguas o por debajo del mínimo quedan pendientes y se excluyen del contraste individual de períodos. La superposición es cualitativa y no representa desplazamientos de servicio.

**Reproducción.** Con el ejemplo de dos pisos creado arriba y el mismo FRAME_DEMO, ejecuta `blender -b "$FRAME_DEMO/Portico.blend" --python-exit-code 1 -P tests/check_blender_homology.py`. Genera Superficies.blend y Superficies.zip con un vano, cuatro paños de losa y una viga continua con dos extremos liberados. Revisa los avisos de contacto de la cimentación del ejemplo. Son independientes del acuerdo entre motores.
