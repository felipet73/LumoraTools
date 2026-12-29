# Optimización conjunta de planta y rasante · 0.225

[Obras viales · 0.226](obras-transversales.md) · Alcantarillas, muros y estabilización por alternativa. Guías 3D de anteproyecto y costos por tramo.

El cálculo se ejecuta en Blender. Civil 3D aporta el dibujo y permite crear una alternativa nativa después de la revisión. El trazado de partida se conserva.

## Preparar el estudio

1. En Civil 3D exporta el corredor con sus secciones, el terreno, el eje, los perfiles y las redes. Actualiza el intercambio si el modelo en Blender es anterior a esta versión. El cálculo necesita trazas y diámetros actuales.
2. Ejecuta **LUMORAPREDIOS** con las polilíneas 2D cerradas de linderos, sin arcos. Conserva los identificadores DWG para poder cotejar los vértices al volver. También se admiten archivos FeatureCollection con coordenadas XY proyectadas en metros en el mismo sistema del dibujo. Cada Polygon debe ser simple, sin huecos ni solapamientos. Se admiten hasta 500 predios y 257 coordenadas por anillo. Convierte antes los archivos en longitud y latitud.
3. En **Terreno y CAD 3D**, importa la revisión, prepara las capas y el diagrama de masas. Indica los límites de la rasante, el paso y las progresivas que deben mantenerse. En los criterios NEVI-12 activa peraltes, sobreancho, vehículo de diseño, **Generar clotoides y optimizar eje** y **Optimización integral y costos del proyecto**.
4. Carga el archivo de predios y revisa cada uso. Las propiedades del archivo son id, use (public, acquire o protected), price en USD/m² e improvements en USD por predio. Las áreas públicas no generan adquisición. Las restringidas excluyen alternativas que las ocupan. El avalúo de mejoras se suma una vez por predio afectado. Revisa siempre el área sin cobertura catastral y los precios nulos, pues pueden subestimar el total.
5. Sustituye los ejemplos del formulario por los del estudio vial, hidráulico y geotécnico, el inventario de servicios y los precios de la obra. Activa la verificación de visibilidad con sus parámetros. Ejecuta el cálculo y examina las advertencias, el tramo crítico, los cruces, los costos y la vista previa antes de aprobar.
6. Guarda los tramos en Presupuestos y Planificación. No dupliques en otros rubros las partidas ya incluidas. Exporta el JSON y usa **LUMORARASANTE** en el dibujo de origen. Se cotejan los predios identificados por handle, las redes de Civil incluidas y la conciliación del cálculo. Si cambian los insumos, vuelve a exportar y a calcular antes de crear el eje y el perfil.

## Interpretar los resultados

- El algoritmo compara un conjunto acotado de clotoides, radios, desplazamientos y cotas de rasante con parábolas verticales. Descarta incumplimientos, da prioridad a la cobertura del catastro y compara costos. No garantiza el mínimo global. Se mantienen las secciones disponibles como base de la comparación. Revisa la reconstrucción del corredor en el dibujo definitivo.
- La ocupación se calcula por intersección en planta del corredor, taludes y franja adicional con los polígonos. Las expropiaciones son estimaciones económicas. Las servidumbres, compensaciones, remanentes y el deslinde legal requieren un estudio específico.
- Para las cunetas se contrastan caudal racional y capacidad de Manning en ambos márgenes, velocidad, pendientes y puntos bajos. Comprueba en campo las descargas, alcantarillas, cuencas y erosión.
- La estabilidad se estima con el modelo estático de talud infinito. Para H/V = m, profundidad vertical z limitada por la altura, cohesión efectiva c, peso unitario γ, presión intersticial relativa ru y fricción efectiva φ, se calcula FS = c(1+m²)/(γzm) + (1−ru)m tan φ. El umbral es del proyecto. Para diseño definitivo estudia estratos, agua, sismo y superficies de falla globales.
- Las redes se contrastan en 3D con la envolvente de obra y la holgura definida. Se puede excluir el cruce o presupuestar una provisión por elemento. Un cruce detectado requiere confirmación y diseño de la solución. Las redes externas sin correspondencia DWG deben revisarse en su fuente.
- El total reúne tierras y transporte, pavimento, cunetas, protección de taludes, adquisición y mejoras, provisión de redes, fijos y contingencia. El plazo del diagrama corresponde al movimiento de tierras. Las autorizaciones y obras adicionales se programan por separado.

## Referencia y validación

[MTOP, NEVI-12, volumen 2A, apartado 2A.204.3.4, págs. 145–146](https://www.mit.gob.ec/wp-content/uploads/downloads/2013/12/01-12-2013_Manual_NEVI-12_VOLUMEN_2A.pdf). Para coordinar planta, perfil y peralte se comprueba que, si la curva vertical intercepta el arco circular, sus tangencias queden en las transiciones correspondientes. Es un criterio conservador de selección para este estudio. Se mantienen las comprobaciones de [geometría y vehículo](eje-articulado.md). Los precios, holguras y coeficientes de suelo son datos de proyecto. El resultado apoya el anteproyecto y requiere validación profesional.

La prueba sintética usa dos revisiones de 300 m, 6 tramos y 7 actividades. En Civil 3D 2027 quedan pendientes la prueba interactiva sobre DWG con predios reales, la regeneración nativa del corredor y la comparación de secciones y volúmenes con el estudio de campo.
