# Catálogos y ensayos por proyecto · 0.260

## Flujo de trabajo

1. Genera el pórtico y aplica [Rediseñar nudos](nudos-columnas.md) en Blender. Guarda el .blend. Confirma las dimensiones comerciales antes de fabricar.
2. En el contexto correcto de Lumora, selecciona un proyecto y conecta Blender. Abre **Ensayos de anclajes → Catálogo y ensayos de nudos**. También se puede acceder desde **Integraciones → ETABS o SAP2000 → Conectar el modelo de Blender** al inspeccionar un pórtico con dispositivos.
3. Pulsa **Leer dispositivos de Blender**. En **Preparar documentos y descargar plantillas** descarga las dos cabeceras. Completa los CSV y súbelos a Archivos del proyecto. Para PDF, abre la página, transcribe los datos y pulsa **Adjuntar página y datos**. El visor conserva una ficha o ensayo por PDF. Usa CSV para un catálogo con varias referencias.
4. Introduce el grado, fu en MPa, el protocolo y sus exigencias de ciclos, límites mínimo y máximo de carga como fracciones de Ab × fy y deslizamiento admisible en mm. Usa los requisitos del especialista del proyecto. La compresión lleva signo negativo. Los datos del fabricante no establecen la demanda.
5. Elige **Agregar catálogo** y **Agregar ensayo**. Pulsa **Verificar conexiones**. Revisa los fabricantes, grupos, referencias, lotes y causas de cada resultado. Una única opción satisfactoria se preselecciona. Si hay varias, elige una y vuelve a verificar. Puedes dejar grupos sin asignar. Solo los registros confirmados cambian el expediente. Un registro marcado FUERA se puede conservar para documentar el incumplimiento.
6. Confirma en Lumora. En Blender abre **Verificar armado · NEC y ACI** y elige la pieza. Desactiva **Solo alertas y pendientes** para ver también las comprobaciones satisfactorias. Guarda el .blend. **Desvincular expediente** conserva la geometría y los archivos fuente.

## Datos y trazabilidad

Los CSV deben tener codificación UTF-8 y separador de punto y coma. Se admite coma o punto decimal sin separador de millares. Respeta los nombres y el orden de las columnas. Se aceptan hasta 12 archivos distintos, 256 KiB por CSV, 20 MiB por PDF y 200 filas de cada clase en un expediente de hasta 512 KiB de datos normalizados.

| Campos | Contenido |
| --- | --- |
| tipo, fabricante, referencia, lote, grado, barraMM | Identidad común a ficha y ensayo. El tipo es cabeza o acoplador. No se mezclan lotes ni diámetros. |
| exteriorMM, largoMM | Diámetro exterior y espesor de cabeza o largo de manguito, en mm. |
| fyMPa, fuMPa, resistenciaKN | Fluencia y resistencia última especificadas de la barra en MPa y resistencia última declarada del conjunto en kN. |
| areaNetaMM2, calificacion | Área neta de apoyo de la cabeza en mm² y declaración ASTM A970. En un acoplador se deja el área vacía y se indica TIPO 2. |
| informe, laboratorio, fecha, validoHasta | Identificación, laboratorio y fechas AAAA-MM-DD. La caducidad se deja vacía si el ensayo no declara una. |
| protocolo, ciclos, minKN, maxKN | Protocolo exacto, ciclos completos y extremos de carga en kN. Cada ensayo debe cubrir el intervalo exigido. |
| residualKN, deslizamientoMM, resultado | Resistencia residual tras ciclos, deslizamiento medido y dictamen APTO o NO APTO. |

La selección se agrupa por tipo, diámetro de barra, diámetro exterior y espesor o largo. Si hay varios lotes instalados en piezas idénticas, se requiere una revisión separada. Los archivos del proyecto se consultan con la sesión y permisos del usuario. La aplicación vuelve a leer el catálogo y el contenido, y comprueba identidad, versión y huella SHA-256 antes de confirmar. La propuesta queda vinculada a la escena, armado, criterios, expediente y selección revisados. Si cambia la geometría o el armado, el cálculo deja pendientes las verificaciones documentales hasta repetir el contraste.

El .blend guarda los datos normalizados, criterios y referencias, incluidos los registros comparados. Quien recibe el modelo puede leer esos datos. La instantánea IFC4 del pórtico incluye en Lumora_Dispositivo la referencia, fabricante, lote, grado, resultado documental y trazas de las fuentes seleccionadas. Comprueba permisos antes de compartir ambos formatos. Los documentos originales y las credenciales permanecen fuera del modelo. Blender trabaja con la versión guardada mientras está desconectado. Para detectar una actualización, retirada o pérdida de acceso, vuelve a leer y verificar en LumoraCloud.

## Alcance técnico

Se mantienen los controles geométricos, de confinamiento y capacidad del pórtico. Se usa el marco de referencia de la versión de cálculo del complemento, NEC-SE-HM 2015 y ACI 318S-14, secciones 18.2.7, 18.8, 25.4.4 y 25.5.7. El especialista debe confirmar edición aplicable, cláusulas del proyecto y equivalencia de protocolos.

- Para el acoplador tipo 2 se contrasta la resistencia declarada con Ab × máx(1,25 fy, fu) / 1000 en kN, con Ab en mm² y fy igual a 420 MPa. Se comprueba también fu del modelo. Se adopta ese umbral como filtro conservador adicional para la resistencia residual ensayada y las cabezas. Esta última extensión es una hipótesis de revisión de Lumora.
- En cabezas se comprueba el área neta declarada de al menos 4 Ab, limitada por la envolvente física menos la barra. Se mantienen los controles de desarrollo, recubrimiento, núcleo y cruces del rediseño.
- El control documental exige evidencia coincidente y contrasta todos los ensayos del producto y lote. No suma ciclos de ensayos independientes. Los datos incompletos, vencidos o sin evidencia permanecen en revisión. Un dato adverso permanece visible incluso si otro ensayo es favorable.
- Una declaración del proveedor o un CSV transcrito no autentican un certificado. Quedan por validar las firmas, el laboratorio y el informe original, la historia completa de los ciclos, anclaje sísmico, montaje, roscas, confinamiento y transferencia al hormigón. Se mantiene un aviso de inspección por línea con dispositivos respaldados.

## Reproducción

Las pruebas `tests/test_joint_catalog.py` y `tests/check_blender_joint_catalog.py` utilizan un fabricante ficticio y un protocolo sintético. En el caso de tres plantas se contrastan 120 cabezas de viga, 48 remates superiores y 48 acopladores. Los 52 avisos de producto por grupos pasan a control documental y se añaden cuatro de inspección. Los 23 avisos de losas, zapatas y arranques se conservan. El resultado es un ejemplo de software, sin autorización para construir.
