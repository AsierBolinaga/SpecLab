# Esquema NXP MIMXRT1060-EVK A2 · Ethernet RMII y diagnóstico

En la EVK del i.MX RT1062, la ruta Ethernet pasa del MAC ENET por RMII al PHY KSZ8081RNB U16 y de ahí al RJ45 J19 con magnéticos integrados. El manual UM11151 también identifica el botón USER SW8 en GPIO5-00 y el LED de usuario D18. Una revisión EVKB o una placa propia exige su propio mapa. No trasladar dirección PHY ni reloj sin contrastar la configuración concreta.

**Entrevista** · ¿Dónde se interrumpe la comunicación, en el enlace, al obtener IP o en la aplicación?

**Prueba propuesta** · Registrar eventos de enlace al retirar y recuperar el cable. Después comprobar dirección IP y recepción de datos de forma independiente.

[NXP · SCH-31357 A2, Ethernet](https://community.nxp.com/pwmxy87654/attachments/pwmxy87654/imxrt/1874/1/i-MX%20RT1060%20EVK%20Schematic.pdf) · [NXP · UM11151, §2.8 y §2.15](https://community.nxp.com/pwmxy87654/attachments/pwmxy87654/imxrt/4730/1/UM11151%20i.MX%20RT%201060.PDF)
