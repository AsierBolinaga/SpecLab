# Telemetría · Silencio, desconexión y plazo de aviso

Que falten datos puede significar pérdida de muestras, emisor detenido o enlace caído. Medir el silencio desde la última muestra válida con un reloj monotónico local. En segundo plano, el navegador puede retrasar temporizadores. Ejemplo por acordar con envíos de 1 s y pestaña visible. Declarar silencio a los 4 s y reservar hasta 1 s para que el aviso sea visible si el máximo pactado es 5 s. Falta validar ese margen en el entorno real.

**Entrevista** · ¿El plazo empieza al cortar la radio o al recibir el último dato? ¿Exige menos de 5 s o como máximo 5 s?

**Prueba propuesta** · Con máximo inclusivo y el mismo origen, 5000 ms cumple y 8 s falla. Ensayar aparte arranque sin muestras, pestaña oculta y vuelta al primer plano.

[MDN · Reloj](https://developer.mozilla.org/en-US/docs/Web/API/Performance/now) · [MDN · Visibilidad](https://developer.mozilla.org/en-US/docs/Web/API/Page_Visibility_API)
