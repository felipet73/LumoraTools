# Huellas, superficies de apoyo y convergencia del tablero · 0.235

## Preparar la comparación

1. Sigue [Tablero de lámina](tablero-lamina.md). En **Geometría, apoyos y tráfico**, activa **Contacto y refinamiento adaptativo**. El bloque opcional `river.shell.contact` conserva la compatibilidad con cálculos anteriores. Instala las versiones 0.235 o posteriores de ambos complementos para intercambiar este bloque.
2. Sustituye los ejemplos por el largo y ancho de la huella **de un neumático** bajo la carga de proyecto, la separación libre de gemelos (cero para ruedas simples), las dimensiones efectivas de la placa y la rigidez vertical por superficie del aparato de apoyo. Para una rigidez total en kN/m divide por el área en m². Guarda la ficha o medición de respaldo del proyecto.
3. Fija los intervalos de barrido por vano, refinamientos máximos y tolerancia relativa. Compara cada alternativa en Lumora y comprueba las guías MEF de las láminas, placas y huellas de referencia en Blender y Civil 3D. La huella dibujada ilustra el eje posterior centrado a mitad de vano cuando cabe, sin identificar la posición crítica de cada esfuerzo. Civil 3D recalcula la propuesta antes de aceptarla.
4. Si hay advertencias, revisa qué magnitud domina. Repite con otra malla inicial y un barrido más denso. Una reacción global estable puede coexistir con oscilaciones locales importantes. La convergencia del barrido de vehículos se estudia por separado.

## Método y lectura

- Presión uniforme sobre rectángulos proyectados en coordenadas desarrolladas, con el desplazamiento por esviaje. La integración de las funciones de forma conserva la resultante y el primer momento sobre el dominio cargado. La parte exterior al puente no se redistribuye. El eje delantero del camión usa dos huellas y los posteriores y el tándem admiten cuatro. Los casos mantienen sus estaciones, carriles, bandas y sentidos en todos los niveles.
- Apoyos elásticos lineales distribuidos por viga. Se integra la rigidez vertical consistente por intersección de placa y celda con cuadratura 2 × 2. En los extremos libres el centro se desplaza media longitud hacia dentro. Se incorpora ese brazo a los estribos y se considera el lado desfavorable en pilas con dos placas independientes. Una presión **media** mínima negativa advierte posible pérdida de contacto. Se requiere verificar levantamiento local, no linealidad, capacidad, giro y detalle de asientos.
- Cada pasada biseca franjas según tamaño, flexión, gradiente y proximidad a apoyos y rodadas. Se conserva una malla conforme. Por cada magnitud se divide la norma máxima de la diferencia entre el mayor de las dos normas máximas y 10⁻⁶. Se agrupan los máximos en lámina, vigas, reacciones, presiones y fatiga equivalente a sección de acero constante. La base carece de comparación.
- Se exigen dos cambios sucesivos dentro de tolerancia en **todos** los grupos y residuo vertical ≤ 10⁻⁵ kN. El informe conserva el historial, ejes finales y presiones por placa. Si se agotan las pasadas o la malla siguiente supera 720 nudos, la alternativa queda para revisión. El indicador de parrilla es independiente. Equilibrio y convergencia numérica no garantizan resistencia.

## Piloto y alcance normativo

El piloto R1/R2 de tres vanos usa huellas de 250 × 220 mm, gemelos separados 60 mm y 24 placas de 300 × 320 mm. La alternativa de menor penalización evaluó 390 casos en cada una de cuatro mallas (104, 190, 325 y 544 nudos). El último cambio de reacción fue 0,15 % y el indicador de fatiga cambió 46,28 %. Queda pendiente con tolerancia de 5 %. No usar sus secciones como diseño aprobado.

Se mantienen las referencias a [NEVI-12 2A §2A.102](https://www.mit.gob.ec/wp-content/uploads/downloads/2013/12/01-12-2013_Manual_NEVI-12_VOLUMEN_2A.pdf) y [volumen 3 §504-3.02](https://www.mit.gob.ec/wp-content/uploads/downloads/2013/12/01-12-2013_Manual_NEVI-12_VOLUMEN_3.pdf) del módulo anterior. Las dimensiones, rigideces, reglas de refinamiento y tolerancias son hipótesis de análisis configurables. Falta contrastar el volumen 2B y las exigencias contractuales con el especialista de puentes. Continúan las simplificaciones del eje para hidráulica y sismo global. Se requiere revisión profesional independiente.

