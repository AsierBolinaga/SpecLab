# SpecLab · Esquemas de seis tarjetas de evaluación

**Lectura del circuito para decisiones de firmware** · 2 de enero de 2027

Estas fichas relacionan señales, componentes y pruebas de software. Los diagramas son interpretaciones funcionales propias de los esquemas enlazados. Las flechas muestran relaciones lógicas o un recorrido de señal, sin especificar direcciones eléctricas, corrientes, la orientación física de un conector ni el conjunto de pasivos. Para cablear, contrastar el PDF de fábrica, la hoja de datos, la revisión física y el montaje. No deducir tolerancias eléctricas del nombre de una red.

| Tarjeta | Referencia que hay que confirmar | Decisión que afecta al firmware |
|---|---|---|
| ESP32-DevKitC | V4 y módulo instalado | Consola, arranque y LED de alimentación |
| ESP32-C3-DevKitM-1 | V1.0, módulo MINI-1 | LED de datos, arranque y ruta USB |
| ESP32-S3-DevKitC-1 | v1.1 frente a la edición inicial | GPIO del LED, selección de USB y memoria |
| ESP32-S2-Saola-1 | Hoja 2 con cajetín V1.2 | GPIO18 compartido y compatibilidad de radio |
| MIMXRT1060-EVK | SCH-31357 A2, placa EVK | PHY Ethernet, depuración y botón de usuario |
| NUCLEO-F446RE | PCB MB1136, plano C04 y puentes | LED en el reloj SPI y ruta del puerto serie |

**Cómo leer las referencias** · J3-10 indica el contacto 10 de J3. U identifica un circuito integrado, R una resistencia, D un diodo o LED y SW un interruptor. SB designa un puente de soldadura en la Nucleo. La indicación NC de las resistencias opcionales señaladas aquí identifica una ruta que el plano deja sin montar. Verificar siempre el ejemplar.

**Regla de entrevista** · Pedir primero referencia, revisión, módulo y periféricos ya conectados. Una foto legible puede aclarar la serigrafía. Separar las señales que son posibles en el chip, las que realmente salen a una cabecera y las que están libres en ese montaje.

**Uso con SpecLab** · Este documento se consulta fuera del índice. Las seis fichas breves de la carpeta de placas están preparadas para el recuperador. Una interfaz que solo muestre el texto del bloque Mermaid puede seguir usando las tablas.

## 1. ESP32-DevKitC V4 · Alimentación y arranque

El plano presenta alternativas de módulo. Esta lectura toma la variante ESP-WROOM-32 dibujada en la hoja 1. Comprobar el módulo real antes de reservar pines de memoria o reutilizar la consola.

```mermaid
flowchart TD
    J["J1 · Micro-USB"] --> P["D3 · EXT_5V"]
    P --> L["D1 · LED rojo por R2"]
    P --> V["U2 · Regulador 3,3 V"]
    V --> M["Módulo ESP32"]
    J --> U["U1 · CP2102N"]
    U --> T["UART0 · TXD0 y RXD0"]
    T --> M
    U --> A["DTR y RTS · Q1 y Q2"]
    A --> B["GPIO0 y EN"]
    B --> M
```

| Función | Red o componente | Consecuencia |
|---|---|---|
| Alimentación | J1, D3, EXT_5V, U2 AMS1117-3.3, VDD33 | D1 responde a la rama de alimentación. Para indicar actividad hay que elegir otra salida. |
| Consola | J3-4 es GPIO1 TX y J3-5 es GPIO3 RX desde el ESP32 | Revisar conflictos con periféricos que usen UART0. |
| Arranque | SW1 une GPIO0 con masa al pulsar. La red sale a J3-14. | Una carga externa en esa línea puede afectar al modo de inicio. |
| Reinicio | SW2 actúa en EN, también presente en J2-2 | Distinguir un reinicio de una lectura de botón de aplicación. |
| Memoria | D0, D1, D2, D3, CMD y CLK en las cabeceras | La guía reserva estas señales para memoria. La etiqueta de cabecera D1 y el componente LED D1 son referencias diferentes. |

**Caso para la entrevista** · «El LED rojo está encendido, ¿puedo asegurar que se está enviando el contador?». Para confirmarlo hace falta observar una secuencia válida en la consola o el receptor.

**Comprobación propuesta** · Anotar el módulo, capturar el inicio por la consola y correlacionar el primer contador recibido con una marca del firmware. Verificar por separado alimentación, arranque y publicación.

[Espressif · Esquema V4, hoja 1 de 1](https://dl.espressif.com/dl/schematics/esp32_devkitc_v4_sch.pdf) · [Guía V4 · Cabeceras y memoria](https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32/esp32-devkitc/user_guide.html)

## 2. ESP32-C3-DevKitM-1 V1.0 · LED direccionable y USB

La referencia de módulo del plano es U4 ESP32-C3-MINI-1. Confirmar que la serigrafía dice DevKitM-1. Un producto llamado «C3 Super Mini» requiere su propio esquema.

```mermaid
flowchart TD
    USB["J2 · Micro-USB"] --> R["R1 y R4 · Ruta montada"]
    R --> P["U3 · CP2102N"]
    P --> M["U4 · ESP32-C3-MINI-1"]
    USB -.-> N["R2 y R3 · NC"]
    N -.-> I["GPIO18 y GPIO19"]
    M --> G["GPIO8 · J3-6"]
    G --> D["R17 · RGB_CTRL"]
    D --> LED["D6 · Entrada DIN"]
    S["SW1 · GPIO9, J3-5"] --> M
```

| Bloque | Referencias del esquema | Qué revisar |
|---|---|---|
| LED de usuario | GPIO8, R17, RGB_CTRL, DIN de D6 | Es direccionable. Una salida fija alta o baja no expresa un color. |
| LED de alimentación | R11 y D5 | Separarlo del RGB que controla la aplicación. |
| Modo de arranque | SW1 en GPIO9. SW2 en CHIP_PU. | La guía identifica GPIO2, GPIO8 y GPIO9 como señales de configuración al arrancar. |
| Consola serie | J3-2 GPIO21 U0TXD, J3-3 GPIO20 U0RXD | El puerto de programación conecta con la UART mediante U3. |
| USB del chip | GPIO18 D− en J3-13 y GPIO19 D+ en J3-14 | R2 y R3 figuran NC. La existencia de esos pines no demuestra que lleguen al conector USB. |

**Caso para la entrevista** · «Quiero mantener el LED de estado y reutilizar GPIO8 para otra función». Registrar el conflicto y comprobar el comportamiento al arrancar antes de proponer una asignación distinta.

**Comprobación propuesta** · Repetir un arranque en frío y un reinicio. Registrar si se obtiene consola por el puerto previsto y si una secuencia de prueba modifica D6 sin confundirlo con D5.

[Espressif · DevKitM-1, hoja 2 de 2](https://dl.espressif.com/dl/schematics/SCH_ESP32-C3-DEVKITM-1_V1_20200915A.pdf) · [Guía C3 · J1 y J3](https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32c3/esp32-c3-devkitm-1/user_guide.html)

## 3. ESP32-S3-DevKitC-1 v1.1 · Dos USB y dos revisiones

La revisión inicial utiliza GPIO48 para el LED RGB. La v1.1 lo mueve a GPIO38. Si el usuario solo confirma «ESP32-S3», la aplicación debe preguntar por el modelo de placa y por su revisión antes de fijar esa señal.

```mermaid
flowchart TD
    J2["J2 · USB a UART"] --> U["U3 · CP2102N"]
    U --> UART["UART0"]
    UART --> S["U4 · ESP32-S3"]
    J4["J4 · USB del chip"] --> DP["GPIO19 D− y GPIO20 D+"]
    DP --> S
    S --> A["GPIO38 · v1.1"]
    A --> HDR["J3-10"]
    A --> B["R17 · RGB_CTRL"]
    B --> LED["D6 · RGB"]
```

| Función | Ruta en v1.1 | Límite del diseño |
|---|---|---|
| RGB | GPIO38 a J3-10 y D6 por R17 | J3-16 expone GPIO48. Su presencia no cambia la conexión del RGB de v1.1. |
| USB nativo | J4 a GPIO19 D− y GPIO20 D+ | Las mismas redes aparecen en J3-20 y J3-19 respectivamente. Evitar asignarlas a otro periférico mientras se usa esa ruta. |
| USB a serie | J2 a U3 y UART0 | Enumerar el puente solo verifica una parte de esta ruta. |
| Memoria | GPIO35, GPIO36 y GPIO37 | Según la guía, revisar su reserva en módulos WROOM-1/1U con memoria octal y WROOM-2. |
| Botones | SW1 en GPIO0 y SW2 en CHIP_PU | Identificar arranque y reinicio en el parte de pruebas. |

**Caso para la entrevista** · El equipo pide una consola y acceso USB nativo simultáneo. Identificar conector por conector qué función debe comprobarse y qué interfaces espera encontrar el ordenador.

**Comprobación propuesta** · Ensayar las dos rutas por separado con firmware adecuado. En una segunda prueba, verificar el LED con la asignación de la revisión confirmada. Registrar el módulo y cualquier GPIO reservado.

[Espressif · S3 v1.1, hoja 2 de 2](https://dl.espressif.com/dl/schematics/SCH_ESP32-S3-DevKitC-1_V1.1_20221130.pdf) · [Guía S3 · Cambios de revisión y memoria](https://docs.espressif.com/projects/esp-idf/en/v5.2/esp32s3/hw-reference/esp32s3/user-guide-devkitc-1.html)

## 4. ESP32-S2-Saola-1 · Radio y bifurcación de GPIO18

**Discrepancia de revisión** · El PDF enlazado por Espressif incluye V1.1 en su nombre. El cajetín de la segunda hoja indica V1.2. Este diagrama interpreta esa hoja concreta. Antes de tomar decisiones sobre el montaje real, contrastar la revisión de la tarjeta y la población de R40 y R41.

```mermaid
flowchart TD
    J["J1 · Micro-USB"] --> UA["R39 y R38 · USB"]
    UA --> U["U4 · CP2102N"]
    U --> S["U1 · ESP32-S2"]
    J -.-> N["R32 y R33 · NC"]
    N -.-> IO["GPIO19 y GPIO20"]
    S --> X["GPIO18"]
    X --> R40["R40 · RGB_GPIO18"]
    X --> R41["R41 · EXT_GPIO18"]
    R40 --> D["U6 · LED RGB"]
    R41 --> H["J3-21"]
```

| Elemento | Evidencia | Implicación |
|---|---|---|
| Radio | ESP32-S2 tiene Wi-Fi y carece de BLE integrado. | Una conexión BLE directa requiere revisar la elección de placa o añadir un periférico externo adecuado. |
| LED y cabecera | R40 y R41 parten de GPIO18 en el dibujo. | Cuando ambas vías están pobladas, comparten una única señal. |
| USB | J1 llega al puente U4. R32 y R33 figuran NC hacia el USB del chip. | Comprobar montaje y camino de datos antes de asignar el conector a una función nativa. |
| Botones | SW1 actúa en GPIO0 y SW2 en CHIP_PU. | Distinguir el botón de arranque de uno libre para la aplicación. |

**Caso para la entrevista** · Si el producto pide BLE directo y la placa disponible es una Saola S2, decidir qué restricción es negociable. Una vía es usar Wi-Fi con servidor. Otra es seleccionar una tarjeta con BLE integrado.

**Comprobación propuesta** · Verificar que la documentación mantiene abierta la decisión hasta que se confirme el hardware. El plan debe identificar el conflicto si intenta asignar GPIO18 simultáneamente al LED y a una señal independiente.

[Espressif · Saola, hoja 2 de 2](https://dl.espressif.com/dl/schematics/ESP32-S2-SAOLA-1_V1.1_schematics.pdf) · [Guía de la placa](https://docs.espressif.com/projects/arduino-esp32/en/latest/boards/ESP32-S2-Saola-1.html) · [Comparativa de chips](https://docs.espressif.com/projects/esp-idf/en/v5.0/esp32s3/hw-reference/chip-series-comparison.html)

## 5. NXP MIMXRT1060-EVK A2 · Separar enlace, IP y aplicación

Esta ficha se limita a la EVK con i.MX RT1062. Se han contrastado el plano SCH-31357 A2, con fecha de revisión de 2018, y la guía de hardware UM11151 rev. 0. La EVKB, la EVKC y las placas propias requieren documentos específicos. Una ruta comprobada en una EVK no demuestra que otro diseño use el mismo transceptor.

```mermaid
flowchart TD
    M["i.MX RT1062"] --> MAC["Controlador ENET"]
    MAC <-->|RMII| P["U16 · PHY KSZ8081RNB"]
    P <-->|Pares de datos| J["J19 · RJ45 con magnéticos"]
    M --> I["Bus I2C1"]
    I --> D["U32 · FXOS8700CQ"]
    SW["SW8 · USER"] --> G["GPIO5-00"]
    G --> M
```

| Bloque | Referencias en la EVK | Implicación para el plan |
|---|---|---|
| Ethernet 10/100 | MAC del RT1062, RMII, PHY U16 KSZ8081RNB, J19 | Confirmar fuente de reloj, reset, dirección del PHY y multiplexado en la combinación de placa y BSP. |
| Sensor de la EVK | U32 FXOS8700CQ sobre I2C1, según UM11151 §2.16 | Revisar bus compartido y versión de PCB antes de añadir otro sensor. |
| Botones | SW3 para reinicio de alimentación, SW8 USER en GPIO5-00 | Acordar qué botón debe originar un evento y cuándo leerlo. |
| Diagnóstico | D18 USER, D20 OpenSDA, D21 de reset | Identificar el indicador observado antes de atribuir un estado a la aplicación. |
| Depuración | J21 para depuración externa, J41 para OpenSDA | Registrar el método de depuración y la alimentación utilizada durante el ensayo. |

**Caso para la entrevista** · «El equipo recupera enlace tras un corte de red, pero deja de publicar por MQTT». El enlace es solo la primera condición. Si el diseño utiliza DHCP, medir por separado recuperación de dirección IP, acceso al broker, establecimiento de la sesión y recepción de la primera muestra.

**Comprobación propuesta** · Ensayar cable desconectado, servidor DHCP temporalmente ausente y broker no disponible en pruebas separadas. Registrar para cada una el instante de detección, el de recuperación y la causa observada. No atribuir a la EVK un segundo PHY por el número de controladores que admita el procesador.

[NXP Community · Plano SCH-31357 A2, bloques y Ethernet](https://community.nxp.com/pwmxy87654/attachments/pwmxy87654/imxrt/1874/1/i-MX%20RT1060%20EVK%20Schematic.pdf) · [NXP · Guía UM11151, §§2.8, 2.12 a 2.17](https://community.nxp.com/pwmxy87654/attachments/pwmxy87654/imxrt/4730/1/UM11151%20i.MX%20RT%201060.PDF)

## 6. ST NUCLEO-F446RE · STM32F446RET6 y placa MB1136

Se ha usado el plano MB1136-DEFAULT-C04 y el manual UM1724 rev. 17. El esquema base MB1136 se utiliza en varios modelos. La tabla 19 selecciona las funciones de los conectores para la variante F446RE. Antes de concluir que una ruta está presente hay que confirmar la revisión de PCB y los puentes instalados.

```mermaid
flowchart TD
    MCU["STM32F446RET6"] --> PA["PA5 · SPI1_SCK"]
    PA --> D["CN5-6 · D13"]
    D --> S["SB21 cerrado"]
    S --> L["LD2 · LED verde"]
    MCU --> U["USART2 · PA2 y PA3"]
    U --> V["SB13 y SB14 · Por defecto"]
    V --> ST["ST-LINK · Puerto virtual"]
    U -.-> ALT["SB62 y SB63 · Ruta alternativa"]
    ALT -.-> AR["D1 y D0 de expansión"]
```

| Contacto o ruta | Señal en F446RE | Implicación |
|---|---|---|
| CN5-6, D13 | PA5, SPI1_SCK | SB21 conecta el LED LD2 a D13 cuando está cerrado. El reloj no puede representar a la vez un indicador independiente. |
| CN5-5, D12 | PA6, SPI1_MISO | Revisar la dirección de la línea desde la perspectiva del controlador. |
| CN5-4, D11 | PA7, SPI1_MOSI | Comprobar la función alternativa seleccionada. |
| CN5-3, D10 | PB6 | Confirmar cómo se controla la selección del periférico en el proyecto. |
| CN5-10 y CN5-9 | PB8 SCL y PB9 SDA de I2C1 | Comprobar las conexiones del módulo de expansión y la carga del bus. |
| USART2 | PA2 y PA3 | UM1724 describe SB13 y SB14 cerrados y SB62 y SB63 abiertos para el puerto virtual predeterminado. No presuponer la ruta alternativa en D1 y D0. |

**Caso para la entrevista** · «Quiero que LD2 indique un error estable mientras leo un sensor por SPI1». Si se utiliza PA5 como reloj con SB21 cerrado, la indicación no es independiente. Revisar la elección del indicador o una asignación alternativa documentada.

**Comprobación propuesta** · Comprobar la revisión y los puentes, documentar el destino de USART2 y comparar la actividad del LED con una transferencia de prueba. Verificar por separado la consola y el enlace con el periférico.

[ST · Plano MB1136 C04, hoja 5](https://www.st.com/resource/en/schematic_pack/mb1136-default-c04_schematic.pdf) · [ST · UM1724, págs. 26 a 28 y tabla 19](https://www.st.com/resource/en/user_manual/um1724-stm32-nucleo64-boards-mb1136-stmicroelectronics.pdf) · [ST · NUCLEO-F446RE](https://www.st.com/en/evaluation-tools/nucleo-f446re.html)

## Plantilla para incorporar otra tarjeta

| Campo | Qué registrar |
|---|---|
| Identificación | Fabricante, placa, revisión física, módulo, variante de memoria y foto de la serigrafía si procede. |
| Evidencia | URL, referencia del plano, cajetín, hoja, tabla o cuadrante, fecha de consulta y posibles discrepancias. |
| Función | Nombre de red, pin del microcontrolador, función alternativa, referencia del componente, conector y contacto. |
| Montaje | Resistencias de selección, puentes, componentes opcionales, estado por defecto y diferencias con el ejemplar probado. |
| Restricciones | Pines de configuración al arranque, memoria, periféricos compartidos, dominio eléctrico y documentación que falta. |
| Firmware | Configuración del BSP, inicialización, modo de fallo, comportamiento esperado y prueba reproducible. |
| Estado | Documentado, propuesto, observado en banco o pendiente de confirmar. |

### Cómo usar la evidencia en los cinco documentos

**Ejemplo propuesto** · Un usuario quiere reconocer cuándo vuelve a llegar información. El indicador local de la placa solo entra en el alcance si el usuario lo pide.

1. El **PRD** recoge quién necesita el aviso de recuperación y para qué.
2. El **documento técnico** identifica la placa, la revisión y el indicador disponible. Registra cualquier decisión de radio pendiente.
3. La **especificación** define el evento observable, las condiciones temporales y qué ocurre si la primera muestra es inválida.
4. El **plan** separa recepción, validación, transición de estado y presentación. Cita la hoja que justifica cada asignación específica.
5. Las **tareas** enlazan cada cambio con el requisito, las dependencias y una verificación. Si no se conoce la revisión, confirmar el hardware precede a fijar el GPIO.

**Límite de la revisión** · Las conexiones se han comprobado documentalmente. Faltan las pruebas eléctricas y funcionales sobre cada ejemplar. Los enlaces se conservan para que un cambio de revisión pueda revisarse sin redistribuir los dibujos del fabricante.
