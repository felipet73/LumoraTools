# Submodelo jerárquico del tablero · 0.241

En el cálculo de rasante activa la lámina Q9, **Refinar por torsión y fatiga** y **Submodelo jerárquico Q9**. Selecciona el vano prioritario o todos. En la revisión de Lumora, **Inspeccionar submodelo** permite volver a un corte aunque haya salido de la lista de pendientes. Cambia de malla para comparar el detalle a la misma escala y revisa el barrido final.

En Blender consulta las propiedades de **MEF · Lámina** y **MEF · Corte**. En Civil 3D 2027 usa **LUMORARASANTE** para recalcular el intercambio. Se identifican los contornos del submodelo, la evolución de nudos, la variación de las mallas y el contraste con ejes finales. La identificación 3.5.5 significa vano 3, viga 5, corte 5.

## Método

- El campo opcional `shell.contact.submodel` admite el entero 1 junto con `focus`. Si se omite se conserva la [secuencia dirigida anterior](refinamiento-dirigido.md). Se mantienen los cortes, la ley de contacto, las combinaciones de carga y las posiciones de los ejes para cada comparación.
- Al agotar las pasadas dirigidas o el margen inicial de 1 800 nudos, cada corte pendiente o sin atender define una región física. Si aparecen otros al resolver se incorporan a la unión. Las regiones persisten aunque el error del corte baje en una pasada. Cada panel afectado se reemplaza por cuatro hijos una sola vez por nivel.
- El submodelo está integrado en el mismo sistema de ecuaciones del puente. En cada borde no conforme se interpolan los cinco grados de libertad con la base cuadrática de la lámina madre. La transformación de rigidez es TᵀKT y la de cargas Tᵀf. Se resuelven simultáneamente el tablero, las vigas excéntricas y los resortes. El resto del tablero responde a los cambios de rigidez de la zona refinada. Se vuelven a integrar las huellas y los apoyos sobre las hojas vigentes.
- Hasta una dimensión de 1/16 del panel original se subdividen las hojas que intersectan el corte. Para los dos niveles más finos se seleccionan centroides dentro de la mitad y el cuarto de sus dimensiones, hacia el extremo de apoyo en el primer y último corte y hacia el centro en los interiores. La franja transversal se centra siempre sobre el alma. Esta localización es una hipótesis numérica. Debe revisarse cuando el detalle crítico se aleja de esa zona.
- El límite es de seis niveles adicionales y 3 200 nudos, incluidos los dependientes. Se cuenta la malla propuesta completa antes de aceptarla. Si no cabe el siguiente nivel o la región agota su resolución se conserva el resultado pendiente. En un tablero discontinuo se mantienen independientes los extremos coincidentes.
- En mallas finas se corrige el residuo de la solución inicial en lotes de hasta 512 columnas reutilizando los factores. La rigidez a flexión de segmentos cortos varía con 1/L³. Para reducir la cancelación se evalúan las fuerzas internas de cada elemento en un marco que se traslada con su primer nudo y se recupera la fuerza conjugada por trabajo virtual. Los resortes conservan los desplazamientos absolutos. Se comprueban las reacciones contra la carga original.

## Criterios y trazabilidad

`contact.local.target.patch` identifica la última malla anterior al submodelo. En el índice i de `picks` se guardan los cortes refinados al pasar de la malla `base + i` a la siguiente. Los índices JSON parten de cero. `splits` permite reconstruir las hojas de cada nivel. La aplicación comprueba también los nudos independientes y la unión geométrica de las regiones. Un corte puede volver a aparecer en `hot`.

Se requieren dos comparaciones espaciales consecutivas dentro de tolerancia tras iniciar el submodelo, dos de posiciones vehiculares sobre la malla final y dos comparaciones espaciales con esas posiciones finales idénticas. Los límites de equilibrio y contacto siguen vigentes. Un corte sin exceso individual puede coexistir con un máximo global pendiente. El estado de convergencia numérica y la compresión de los apoyos se informan por separado.

Para reproducir el estudio R1, conserva la alternativa 4, la longitud total de 16 m, los tres vanos continuos con seis vigas, el radio de 75 m, el esviaje de 12°, siete paneles iniciales por vano, el corte de 0,60 × 0,45 m, el refinamiento inicial del 5 %, la pendiente de fatiga 3, la tolerancia del 5 % y la prioridad del vano 3. Los casos de dos vanos en las pruebas cubren un límite de recursos y un barrido que no converge, incluso cuando se estabiliza la malla.

## Alcance de la verificación

El marco de referencia es [NEVI-12, volumen 2A, §2A.204.6.3 (4)](https://www.mit.gob.ec/wp-content/uploads/downloads/2013/12/01-12-2013_Manual_NEVI-12_VOLUMEN_2A.pdf) y su remisión a las especificaciones AASHTO para puentes. Los topes, las bandas y el 5 % corresponden al procedimiento numérico de Lumora. La estabilización mide sensibilidad a la discretización local, sin garantizar el error absoluto en zonas sin refinar ni la vida a fatiga. Antes de utilizar el cálculo para dimensionar se requiere verificar la edición contractual, el volumen 2B, las cargas y el tránsito del proyecto, las categorías de detalle, los apoyos y un modelo independiente bajo revisión profesional.
