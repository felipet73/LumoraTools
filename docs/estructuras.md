# Estructuras de hormigón armado en Blender 0.59

Alcance preliminar. Las referencias corresponden a la NEC 2015 y a ACI 318S-14 utilizado en la guía ecuatoriana. Verifica la edición exigida en el proyecto, las ordenanzas y los estudios del sitio con profesionales responsables. El módulo cubre verificaciones seleccionadas y no certifica cumplimiento integral.

## Cargas y combinaciones

- NEC-SE-CG §3.4. Se generan 13 ramas de las siete combinaciones. Se conserva L íntegra. Con Q = máx(Lr, S, R lluvia) se evalúan 1,4D, 1,2D + 1,6L + 0,5Q, 1,2D + 1,6Q + (L o ±0,5W), 1,2D + L + 0,5Q ± W, 1,2D + L + 0,2S ± E, 0,9D ± W y 0,9D ± E.
- La tabla 9 proporciona siete mínimos de carga uniforme. Rige el mayor de L introducida y el mínimo elegido. Para bodegas confirma la mayor carga prevista. Revisa aparte cargas concentradas, empujes, nieve si aplica, construcción, temperatura, equipos y demás acciones particulares. La carga directa adicional es permanente, lineal en vigas o franjas y axial en columnas y zapatas.
- W y E son efectos locales de casos compatibles con sus signos respectivos, en kN y kN·m. Se invierte simultáneamente el signo de sus componentes. La envolvente de cada esfuerzo puede proceder de una combinación diferente. Para interacción P–M se evalúan los pares de la misma rama.

## Sismo

- NEC-SE-DS §§3.3.1, 4.1, 6.1.7, 6.2.2 y 6.3. W sísmico es D total de piso y para bodegas D + 0,25L. El usuario aporta las masas a través de estos pesos y las rigideces laterales efectivas. No se calculan rigideces fisuradas a partir de las mallas.
- Z de las zonas I–VI, con 0,50 como referencia mínima en VI. Suelos A–E, tablas 3–5. Para el modo fundamental Sa = η Z Fa mín(1, (Tc/T)^r), Tc = 0,55 Fs Fd/Fa. Se usa 5 % de amortiguamiento. En modos superiores con T menor a T0 = 0,10 Fs Fd/Fa se usa la rama inicial ascendente. Perfil F fuera de alcance. En ocupación especial, esencial o cuando se marca el estudio específico, se exige Sa de sitio en cada eje al período de diseño y se compara con la general. Consulta microzonificación y exigencias para ciudades de más de 100 000 habitantes. Una ordenada aislada no permite calcular el espectro modal de sitio.
- Estático equivalente por eje. Se usa Ta = Ct H^α, o período de Rayleigh limitado a 1,30 Ta si hay rigideces completas. Cortante V = I Sa W/(R φP φE). Distribución proporcional a Wi hi^k, con k entre 1 y 2. Se muestran fuerza de piso, cortante, momento basal y derivas. La deriva inelástica estimada es 0,75 R veces la deriva elástica de diseño. Se alerta sobre el 2 % para hormigón y acero.
- Comparación modal con el espectro general y rigideces completas. Base fija, diafragmas rígidos, una traslación lateral por piso en cada modelo plano. Se resuelve Kφ = ω²Mφ, se incluyen todos los modos, se verifica la suma de masas efectivas y se combinan respuestas con CQC al 5 %. El cortante elástico se reduce con I/(R φP φE) y el resultado se escala como mínimo al 80 % del estático, o al 85 % si se indica irregularidad o algún φ menor que 1. Los máximos modales no son simultáneos. No se deben sumar los cortantes de piso.
- El reparto opcional a columnas emplea únicamente el cortante estático del nivel indicado, con M = Vh/2. Se rechaza más de 100 % en un piso y eje. Una asignación parcial puede dejar fuerzas sin distribuir. Para otro mecanismo introduce esfuerzos de un análisis externo con fracción cero.
- Falta resolver el pórtico espacial, torsión y excentricidad accidental, simultaneidad de componentes ortogonales y vertical, P-Δ, interacción suelo–estructura, irregularidades y requisitos de desempeño. Verifica la aplicabilidad del método y los límites de R. Las advertencias no cubren todas las condiciones normativas.

## Piezas

Secciones rectangulares macizas de hormigón de peso normal, f’c de 21 a 55 MPa, acero fy = 420 MPa y Es = 200 GPa. Las caras deben corresponder a un único prisma, con hasta 20 000 vértices. Se detectan giros en planta. Se comprueban dimensiones en m y esfuerzos en kN y kN·m. Las secciones se calculan en mm, N y MPa. Las alternativas son ensayos discretos de mayor tamaño con los diámetros indicados.

| Pieza | Verificaciones preliminares | Revisiones pendientes |
| --- | --- | --- |
| Viga | Biapoyada, qL²/8 y qL/2, inversión de momentos locales, bloque rectangular, φ = 0,90 con εt ≥ 0,005, límites de cuantía, cabida en una capa por cara y estribos de dos ramas por cortante sin aporte de hormigón | Continuidad, redistribución, cortante por capacidad, anclaje, empalmes, confinamiento, flecha y fisuración |
| Losa | Franja unidireccional biapoyada, espesor de referencia L/20, cortante con φ = 0,75, acero principal y mínimo transversal | Acción bidireccional, continuidad, aberturas, punzonamiento, servicio y detalle |
| Columna | Armadura perimetral simétrica, 1–3 %, esbeltez Kℓ/(0,3 mín(b,h)), aviso sobre 22, compatibilidad de deformaciones uniaxial, φ constante conservador 0,65 y límite axial 0,80φPn | Biaxialidad, segundo orden, cortante por capacidad, columna fuerte, nudos y confinamiento |
| Zapata | Apoyo interior centrado. Presión bruta gravitatoria de servicio con peso propio y relleno frente a q admisible **bruta** del estudio. Presión neta última Pu/A, flexión, corte en cada sentido y punzonamiento a d/2. Recubrimiento mínimo del módulo 75 mm | Capacidad y asentamientos del sitio, interacción, W y E de servicio, vuelco, deslizamiento, excentricidad, transferencia y reparto del acero |

No se generan planos de armado ni se modifican dimensiones. Contrasta recubrimientos, diámetros comerciales, árido, exposición, resistencia, longitudes de desarrollo y deformaciones con el proyecto. Las zapatas no admiten momentos ni cortantes introducidos y no se modelan pilotes, losas de cimentación o zapatas combinadas.

## Reproducir el ejemplo

Ejecuta desde la raíz del repositorio con Blender 4.3 y una carpeta existente y vacía en la variable de entorno STRUCT_DEMO.

```sh
blender -b --factory-startup --python-exit-code 1 --python tests/check_blender_structural.py
```

El ejemplo reúne cuatro piezas independientes con una referencia sísmica de tres pisos. No representan el modelo resistente de un edificio construido. Se adoptan 1 000 kN permanentes por nivel, Z = 0,40, Fa = 1,20, η = 2,48 y R = 8 en X. El cortante estático esperado es 446,4 kN. La viga de 220 × 300 mm está deliberadamente fuera del rango para probar los avisos. Revisa el caso de la zapata con q admisible ficticia de 200 kPa.

## Fuentes consultadas

- [NEC-SE-CG](https://www.mit.gob.ec/wp-content/uploads/downloads/2026/03/1.-NEC-SE-CG-Cargas-No-Sismicas.pdf)
- [NEC-SE-DS](https://www.mit.gob.ec/wp-content/uploads/downloads/2026/03/2.-NEC-SE-DS-Peligro-Sismico-Diseno-sismorresistente.pdf)
- [NEC-SE-GC](https://www.mit.gob.ec/wp-content/uploads/downloads/2026/03/4.-NEC-SE-GC-Geotecnia-y-Cimentaciones.pdf)
- [NEC-SE-HM](https://www.mit.gob.ec/wp-content/uploads/downloads/2026/03/5.-NEC-SE-HM-Estructuras-de-Hormigon-Armado.pdf)
- [Guía práctica de diseño de estructuras de hormigón armado · NEC 2015 y referencias ACI 318S-14](https://www.mit.gob.ec/wp-content/uploads/downloads/2026/03/2.-Guia-practica-para-el-diseno-de-estructuras-de-hormigon-armado.pdf)
