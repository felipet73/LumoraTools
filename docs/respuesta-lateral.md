# Derivas, cortante basal y participación modal · 0.253

## Comparar una revisión

1. Calcula el pórtico y sigue el [intercambio de resultados con ETABS y OpenSees](comparacion-3d.md). Al importar cada JSON, Blender actualiza la comparación de todos los pares de motores de la misma revisión. El último archivo de cada motor reemplaza al anterior.
2. En **Lumora → Estructuras → Pórtico**, abre **Derivas, cortante y modos XY**. Elige el par de motores. El grupo 1 contiene los modos. Los demás corresponden a casos básicos, combinaciones de diseño y servicio D+L cuando procede. El panel indica qué grupos revisar. Si el archivo proviene de una versión anterior, usa **Reevaluar tolerancias** y guarda el archivo.
3. En la integración de ETABS de Lumora, abre **Derivas, cortante basal y modos XY**. Filtra por par, grupo y estado. El informe HTML incluye los mismos selectores y el ZIP incorpora `respuesta.csv` con la revisión, los motores, las magnitudes, las unidades, los márgenes y las hipótesis de cada grupo.
4. Corrige la configuración del análisis que corresponda y repite el intercambio. Reevalúa sin volver a importar si solo cambian los márgenes. Guarda el archivo `.blend` para conservar la revisión y los resultados.

## Interpretar los valores

- **Cortante basal**. Cada eje se calcula como el negativo de la suma algebraica de las reacciones horizontales de todos los apoyos, en kN. Esta convención conserva el signo de la carga aplicada. Si falta una reacción, el cortante queda pendiente para los pares y combinaciones afectados.
- **Deriva de entrepiso**. Para X e Y se resta el desplazamiento medio ponderado por la distribución de masa del piso inferior al del superior y se divide por la altura del entrepiso. El primer piso usa la base común restringida a traslación. Se muestran partes por millón. Una deriva de 1000 ppm equivale a 0,1 %. Se usa primer orden sin amplificar. La deriva de borde, la deriva amplificada de diseño y la envolvente espectral requieren controles separados.
- **Período y participación**. Se usan las flexibilidades de cada motor y las mismas masas traslacionales XY del paquete de cálculo. La comparación empareja directamente las formas de cada par mediante el MAC ponderado por masa. Cambiar el signo, la normalización o el orden de los modos conserva la correspondencia. En modos próximos con subespacios compatibles se comparan los períodos ordenados y la suma de masas del grupo. Los emparejamientos dudosos quedan pendientes.
- **Masa efectiva**. Para una dirección de excitación r, forma φ y matriz de masas M se calcula el porcentaje `100 × (φᵀ M r)² / [(φᵀ M φ) (rᵀ M r)]`. El acumulado suma los modos disponibles por dirección. Desde la versión 0.254, Blender [extrae los modos por objetivo de masa](espectro-espacial.md). La referencia externa admite hasta 192 cargas unitarias compartidas entre modos e interfaces. Un acumulado parcial requiere revisar la cobertura antes de concluir que se alcanzó la masa exigida. La falta de base modal permite continuar con los controles estáticos.

Las comparaciones usan la diferencia B − A. Para derivas, períodos y fuerzas se suma al margen absoluto un porcentaje del mayor valor absoluto. La participación usa exclusivamente puntos porcentuales. Los valores iniciales son 1 % relativo, 10 ppm, 1 ms, 0,01 kN, 0,5 puntos porcentuales de masa y MAC mínimo de 0,90. El responsable del proyecto puede ajustarlos en **Tolerancias de comparación**. Son umbrales de revisión, sin valor de certificación normativa.

## Diagnóstico

| Evidencia | Comprobación sugerida |
| --- | --- |
| Cortante de magnitud similar y signo contrario | Sentido de las cargas y convención de las reacciones |
| Componentes intercambiadas o factor cercano a 1000 | Ejes, rotación y conversión entre N y kN |
| Cortante similar y diferencia de deriva localizada | Rigidez fisurada, continuidad del piso, diafragma, liberaciones y apoyos |
| Período distinto con MAC alto | Relación aproximada de rigidez modal B/A igual a (T_A/T_B)² bajo masa común |
| Masa efectiva distinta con masas de entrada comunes | Orientación de las formas, acoplamiento torsional y restricciones |
| Dos motores coinciden y el tercero difiere de ambos | Revisar primero el tercero si la cobertura es completa |

Las hipótesis orientan la revisión técnica. La comparación usa la masa común exportada y cargas equivalentes de primer orden. Las tablas modales nativas con otra fuente de masa, el análisis espectral y el historial de tiempo tienen alcances diferentes. El contraste independiente de los ejemplos flexibles usa los autovalores y las masas participantes de OpenSeesPy. Queda verificar el conector con la versión licenciada de ETABS y los modelos del proyecto.
