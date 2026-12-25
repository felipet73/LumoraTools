# Lumora dentro de Tekla Structures y ETABS

Versión experimental para Windows x64. Los comandos se ejecutan dentro de la aplicación que tiene abierto el modelo. El intercambio de la selección es local, mediante archivos JSON. No requiere subir el proyecto, entregar credenciales, ejecutar scripts del modelo ni conectar con la nube. Cada aplicación necesita su propia instalación y licencia.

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

## Ida y selección de vuelta

1. Usa **Enviar selección a Blender**. El archivo contiene entre 1 y 5000 barras, hasta 8 MiB, con nombre del modelo, identificadores, ejes globales en milímetros, perfil y material cuando está disponible.
2. En Blender 4.2 o posterior instala Lumora 0.82. En **N → Lumora → Estructuras → Acero → Pórtico 3D → Tekla Structures · ETABS** abre **Importar barras JSON**. Para coordenadas geográficas grandes, activa **Primer nudo en el cursor 3D**. Se crea una colección por importación.
3. Se modelan perfiles I simétricos idealizados cuando hay dimensiones y orientación. Las demás barras quedan como ejes de referencia. ETABS aporta el eje entre nudos. No se transfieren excentricidades de inserción, recortes, uniones, liberaciones, cargas, combinaciones ni resultados. Verifica orientación, grado del acero y condiciones de apoyo antes de usar perfiles ortogonales en el cálculo de Blender.
4. En Blender selecciona un subconjunto y pulsa **Localizar selección en origen**. Guarda otro JSON. El botón equivalente dentro de Tekla o ETABS comprueba aplicación, nombre de modelo, identificador, perfil y extremos originales con tolerancia de 0,1 mm antes de seleccionar. Una copia idéntica del proyecto puede conservar esos mismos identificadores. La selección de vuelta utiliza los datos originales incluso si editaste los objetos de Blender. No escribe geometría en el modelo de origen.

## Comprobación

Desde la raíz, con .NET 10 y Blender en el PATH, ejecuta en PowerShell los siguientes comandos. Las pruebas generan y vuelven a leer dos paquetes de ejemplo. En los programas de escritorio comprueba además la carga del diálogo, una selección con perfiles girados, una barra desplazada entre exportación y retorno y el cierre sin cambios en el modelo.

```powershell
$env:MEMBER_DEMO = (New-Item -ItemType Directory -Force dist/members).FullName
dotnet run --project structures/Tests -- $env:MEMBER_DEMO
blender -b --factory-startup --python-exit-code 1 -P tests/check_blender_members.py
dotnet run --project structures/Tests -- $env:MEMBER_DEMO $env:MEMBER_DEMO
```
