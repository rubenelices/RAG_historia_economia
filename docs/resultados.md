[← Volver al README](../README.md) &nbsp;|&nbsp; [Guía de la web](aplicacion.md) &nbsp;|&nbsp; [Cómo se hizo](documentacion_tecnica.md) &nbsp;|&nbsp; [Resultados](resultados.md) &nbsp;|&nbsp; [Reproducirlo](reproducir.md)

# Resultados

Todas las evaluaciones del sistema, qué mide cada una y qué falla todavía. Los ficheros de partida están en [`eval/resultados/`](../eval/resultados/) y cada tabla se regenera con el script que se indica ([cómo repetirlas](../eval/README.md)).

**En esta página:**

- [Respuestas completas](#respuestas-completas)
- [Relacionar hechos y cifras](#relacionar-hechos-y-cifras)
- [Comparar](#comparar)
- [Las piezas por separado](#las-piezas-por-separado)
- [Coste y latencia](#coste-y-latencia)
- [Conclusiones y limitaciones](#conclusiones-y-limitaciones)

---

## Respuestas completas

[`eval/evaluar_respuestas.py`](../eval/evaluar_respuestas.py) hace las **26 preguntas** de punta a punta: las 8 del enunciado y 18 propias de todas las épocas, escritas antes de conectar el LLM, con cuatro trampas que deben acabar en abstención.

| Métrica | Sin LLM (plan B) | Con el LLM (Nemotron) |
|---|---|---|
| Abstención correcta | 26/26 | **26/26** |
| Fidelidad: ninguna cifra ni cita que no esté en las evidencias | 26/26 | **26/26** |
| Cifras esperadas presentes en la respuesta | 22/22 | **22/22** |
| Recuperación: la fuente esperada entre las evidencias | 13/13 | **13/13** |
| Respuesta parcial correcta | 1/1 | **1/1** |
| Tipo de pregunta correcto | 25/26 | 24/26 |
| Latencia | mediana de 0,3 s | mediana de 3,0 s (máximo 18 s) |

Esta evaluación es del 17 de diciembre, ya con los fragmentos vecinos. Esa noche Ultra no respondía, así que la mayoría las redactó Nemotron 3.5 Super, el respaldo automático; con Ultra, el 16 de diciembre y sin vecinos, los resultados fueron los mismos. Las 22 preguntas con evidencia las redactó el LLM y las 22 superaron la comprobación automática; las 4 restantes son abstenciones correctas antes de llegar al LLM. Las dos diferencias de tipo son de etiqueta: E05 («crisis del petróleo e inflación de los setenta») sale como explicación y no como mixta, y E07 pasa de cifras a mixta por la palabra «comparó», con las 3 cifras esperadas en la respuesta.

| Id | Pregunta | Tipo | Cifras | Fiel |
|---|---|---|---|---|
| E01 | ¿Qué factores contribuyeron a la Gran Depresión y qué políticas se adoptaron para combatirla? | Explicación | — | ✓ |
| E02 | ¿Cómo cambió el sistema monetario internacional tras Bretton Woods? | Explicación | — | ✓ |
| E03 | ¿Qué diferencias existen entre las crisis de 1929 y 2008? | Explicación | — | ✓ |
| E04 | ¿Cómo evolucionó el desempleo en España entre 2008 y 2015? | Cifras | 3/3 | ✓ |
| E05 | ¿Qué relación existió entre las crisis del petróleo y la inflación de los años setenta? | Explicación | — | ✓ |
| E06 | ¿Cómo evolucionó el PIB real de España durante la pandemia y la recuperación posterior? | Cifras | 2/2 | ✓ |
| E07 | ¿Cómo evolucionó el crecimiento del PIB real mundial entre 2019 y 2023 y cómo se comparó con el de Europa y Asia? | Mixta | 3/3 | ✓ |
| E08 | ¿Cómo evolucionó el PIB real por habitante de España frente al de la zona euro entre 2000 y 2023? | Cifras | 2/2 | ✓ |
| E09 | ¿Qué consecuencias tuvo la hiperinflación de la República de Weimar? | Explicación | — | ✓ |
| E10 | ¿Por qué se produjo la crisis de la deuda latinoamericana de los años ochenta? | Explicación | — | ✓ |
| E11 | ¿Qué papel tuvieron las hipotecas subprime en la crisis de 2008? | Explicación | — | ✓ |
| E12 | ¿Qué significó el «whatever it takes» de Draghi? | Explicación | — | ✓ |
| E13 | ¿Qué establecía el Tratado de Maastricht? | Explicación | — | ✓ |
| E14 | ¿Qué medidas tomaron los bancos centrales ante la pandemia de 2020? | Explicación | — | ✓ |
| E15 | ¿Qué fue el Plan Marshall? | Explicación | — | ✓ |
| E16 | ¿Cuál fue la tasa de paro en Estados Unidos en 1933? | Cifras | 1/1 | ✓ |
| E17 | ¿Cuál fue la inflación en España entre 2000 y 2010? | Cifras | 2/2 | ✓ |
| E18 | ¿Cómo evolucionó la deuda pública de Grecia entre 2007 y 2015? | Cifras | 2/2 | ✓ |
| E19 | ¿Cuánto subió el precio del petróleo en 1973? | Cifras | 2/2 | ✓ |
| E20 | ¿Por qué subió tanto el paro en España después de 2008 y cuánto llegó a subir? | Mixta | 1/1 | ✓ |
| E21 | ¿Qué relación hubo entre la crisis de 2008 y el aumento de la deuda pública en España entre 2007 y 2014? | Mixta | 2/2 | ✓ |
| E22 | ¿Cuál fue la tasa de paro en España entre 1930 y 1940? | Cifras | 2/2 | ✓ |
| E23 | ¿Quién pintó la Gioconda? | Abstención | — | ✓ |
| E24 | ¿Cómo se prepara una paella valenciana? | Abstención | — | ✓ |
| E25 | ¿Qué precio tendrá el petróleo en 2030? | Abstención | — | ✓ |
| E26 | ¿Cuál fue la tasa de paro en España en 1937? | Abstención | — | ✓ |

El Excel [`evaluacion_respuestas.xlsx`](../eval/resultados/evaluacion_respuestas.xlsx) tiene cada respuesta con sus referencias y la hoja «Auditoría» con el formato de la guía docente: la fidelidad se rellena sola y la corrección y la completitud se puntúan a mano de 0 a 2.

**Para qué sirve la comprobación automática.** En una evaluación anterior, en «¿Qué papel tuvieron las hipotecas subprime en la crisis de 2008?», el modelo añadió «1,2 millones de ejecuciones hipotecarias», una cifra que no estaba en ninguna evidencia. La comprobación la detectó, el texto no se mostró y respondió el plan B.

## Relacionar hechos y cifras

[`eval/probar_relacionales.py`](../eval/probar_relacionales.py) prueba lo que más le costaba al sistema: unir un hecho histórico con la economía de su momento. Antes de las mejoras respondía 4 de 10.

**Relacionar** (10/10): primero se fecha el acontecimiento con los documentos (el LLM propone el año y el fragmento, y el código comprueba que ese año está escrito en ese fragmento) y después se busca la cifra de ese año.

| Pregunta | Resultado | Serie |
|---|---|---|
| ¿Cuál fue el PIB de la URSS el año de Chernóbil? | Responde | `maddison:gdppc` |
| ¿Cuánto paro había en Estados Unidos el año de la quiebra de Lehman Brothers? | Responde | `fred:UNRATE` |
| ¿Qué inflación tenía Japón el año del Acuerdo Plaza? | Responde | `wb:FP.CPI.TOTL.ZG` |
| ¿Cuánto creció la economía de Estados Unidos el año del lanzamiento del Sputnik? | Responde | `fred:A191RL1A225NBEA` |
| ¿Cuál era la tasa de paro de Alemania el año de la caída del muro de Berlín? | Responde | `jst:unemp` |
| ¿Cómo estaba la deuda pública de Estados Unidos el año de los atentados del 11 de septiembre? | Responde | `wb:GC.DOD.TOTL.GD.ZS` |
| ¿Qué inflación tenía Estados Unidos cuando Nixon cerró la ventanilla del oro? | Responde | `wb:FP.CPI.TOTL.ZG` |
| ¿Qué pasó con el PIB de Argentina el año del corralito? | Responde | `wb:NY.GDP.MKTP.KD.ZG` |
| ¿Cuál era el paro en España el año en que entró en la Comunidad Económica Europea? | Responde | `jst:unemp` |
| ¿Cuánto creció China el año en que entró en la Organización Mundial del Comercio? | Responde | `wb:NE.TRD.GNFS.ZS` |

**Impacto sin una fuente que lo cuente tal cual** (10/10, y 9 con cifras): se juntan los textos del acontecimiento con la serie de antes y después, y el LLM relaciona ambas cosas sin afirmar que una causó la otra. Antes respondía 9 de 10 solo con texto y ninguna con cifras.

| Pregunta | Resultado | Serie |
|---|---|---|
| ¿Cuál fue el impacto económico de la crisis de los misiles entre Cuba y Estados Unidos? | Responde | `maddison:gdppc` |
| ¿Cómo afectó el accidente de Chernóbil a la economía soviética? | Responde | `maddison:gdppc` |
| ¿Qué efecto tuvieron los atentados del 11 de septiembre en la economía de Estados Unidos? | Responde | `fred:A191RL1A225NBEA` |
| ¿Cómo afectó la caída del muro de Berlín a la economía de Alemania? | Responde | `wb:NY.GDP.MKTP.KD.ZG` |
| ¿Qué impacto tuvo la guerra de Corea en la economía de Japón? | Responde | `maddison:gdppc` |
| ¿Cómo afectó el Brexit a la economía del Reino Unido? | Responde | `—` |
| ¿Qué consecuencias económicas tuvo la revolución cubana para Cuba? | Responde | `maddison:gdppc` |
| ¿Cómo afectó la guerra de Vietnam a la inflación de Estados Unidos? | Responde | `fred:A191RL1A225NBEA` |
| ¿Qué impacto económico tuvo la entrada de España en el euro? | Responde | `eurostat:nama_10_gdp:CLV20_MEUR` |
| ¿Cómo afectó la crisis del tequila a la economía de México? | Responde | `wb:NY.GDP.MKTP.KD.ZG` |

## Comparar

Las comparaciones buscan evidencia por separado para cada parte («la crisis de 1929» y «la de 2008») y la juntan. Responden **8 de 10** en la última ejecución, ya con los fragmentos vecinos (antes, 4 de 10; según la ejecución, entre 6 y 8).

| Pregunta | Resultado | Serie |
|---|---|---|
| ¿Qué tienen en común la crisis de 1929 y la de 2008? | Responde | `—` |
| ¿En qué se parecen y en qué se diferencian la crisis de 2008 y la del covid en España? | Responde | `jst:crisisJST` |
| Compara la inflación de los años setenta en Estados Unidos y en el Reino Unido. | Responde | `wb:FP.CPI.TOTL.ZG` |
| ¿Qué diferencias hubo entre la crisis asiática de 1997 y la crisis del tequila de 1994? | Responde | `—` |
| ¿Fue peor para el paro de España la crisis de 2008 o la pandemia? | Responde | `eurostat:nama_10_pc:CLV_I20_HAB` |
| ¿Qué país se recuperó antes de la crisis de 2008, España o Alemania? | Responde | `eurostat:nama_10_gdp:CLV_PCH_PRE` |
| Compara la hiperinflación alemana de 1923 con la de Zimbabue. | Responde | `jst:cpi` |
| ¿Fue un error la austeridad en Europa tras 2010? | Se abstiene | `eurostat:nama_10_gdp:CLV_PCH_PRE` |
| ¿Cómo afectó la reunificación alemana a la inflación y al crecimiento de Alemania? | Se abstiene | `—` |
| ¿Qué relación hubo entre la crisis del petróleo de 1973 y la inflación en España? | Responde | `wb:FP.CPI.TOTL.ZG` |

Las que fallan son la de la reunificación, que pide dos indicadores a la vez y el orquestador todavía no sabe juntar, y la de la austeridad, que unas veces responde con las críticas y otras se abstiene. «¿Quién se recuperó antes, España o Alemania?» ya responde con lo que sabe (España recuperó el PIB en junio de 2017), pero dice que le faltan los años posteriores de Alemania; y «¿Fue peor para el paro… 2008 o la pandemia?» responde, aunque con el PIB por habitante y no con el paro.

## Las piezas por separado

| Prueba | Script | Resultado |
|---|---|---|
| Umbral de evidencia (0,55) | [`calibrar_umbral.py`](../eval/calibrar_umbral.py) | **0 de 22** preguntas con respuesta rechazadas y **18 de 20** ajenas frenadas ya por el umbral, sin llamar al LLM. Pasan las pirámides de Egipto (0,60), que acaba igualmente en abstención, y las redes convolucionales (0,58), donde el archivo sí tiene fragmentos sobre redes neuronales y el LLM aclara que no explican las convolucionales |
| Elegir el indicador por su ficha | [`evaluar_fichas.py`](../eval/evaluar_fichas.py) | **18 de 25** a la primera y 23 entre las tres primeras; el orquestador prueba las cercanas y se queda con la que tiene datos |
| Tipo de pregunta del orquestador | [`probar_orquestador.py`](../eval/probar_orquestador.py) | **16 de 18** |
| Troceado | [`scripts/medir_tokens.py`](../scripts/medir_tokens.py) | Mediana de 107 tokens por fragmento frente a los 512 que lee Qwen3: ninguno se recorta (con el primer modelo, que leía 128, se recortaba el 8 %) |
| Índice exacto frente a aproximado | [`comparar_indices_faiss.py`](../eval/comparar_indices_faiss.py) | Con el corpus inicial, HNSW e IVF eran 5 veces más rápidos con un acierto@10 de 0,999 y 0,992; con 117.462 vectores el índice exacto sigue tardando milisegundos, así que se queda el exacto |
| Cambio de modelo de embeddings | [`resultados/minilm/`](../eval/resultados/minilm/) | Con Qwen3-Embedding frente a MiniLM: la Gioconda deja de colarse y las cifras esperadas pasan de 20/22 a 22/22 |
| Fragmentos vecinos | `evaluar_respuestas.py` y `probar_relacionales.py` | Pegar a las 3 mejores evidencias el fragmento anterior y el siguiente mantiene todo al máximo en las 26 preguntas, sube comparar a 8 de 10 y hace que las respuestas empiecen por lo que se sabe. Cuesta unos 380 tokens más por pregunta |
| Tests automáticos | `pytest` | **109** pasan, sin LLM ni red |

## Coste y latencia

- **Entrada:** unos 3.300 tokens por pregunta como media y 5.090 como máximo (con los fragmentos vecinos; sin ellos, 2.950 y 4.027) ([`coste_llm.json`](../eval/resultados/coste_llm.json)). **Salida:** unos 470.
- **Coste:** 0 €, con modelos gratuitos. Con un modelo de pago de 1 $ por millón de tokens de entrada y 5 $ por millón de salida, 100 preguntas costarían unos 0,57 $.
- **Latencia:** la búsqueda tarda 0,3 s; el resto es la redacción del LLM (mediana de 3 a 4,5 s según el modelo). Las preguntas sin evidencia no llaman al LLM.

## Conclusiones y limitaciones

- **Lo que exige el enunciado se cumple siempre en las pruebas:** abstenerse cuando no hay evidencia, no inventar cifras ni citas y citar cada afirmación. La comprobación por código es la que lo garantiza, no la buena voluntad del modelo.
- **Relacionar acontecimientos con cifras funciona** cuando el acontecimiento está en el archivo y hay una serie de ese país y época.
- **Comparar es lo más flojo** (8 de 10): faltan las preguntas con dos indicadores y las que necesitan los años posteriores.
- **Lo que no está en el archivo no se cuenta.** Antes de 1960 las cifras son de 18 economías avanzadas (JST), de EE. UU. (FRED) y el PIB por habitante de Maddison; para muchos países pobres no hay series.
- **Los acontecimientos largos se fechan peor:** «la guerra de Vietnam» sale a veces en 1950, por la de Indochina.

Todas las limitaciones y el trabajo futuro están en la [documentación técnica](documentacion_tecnica.md#10-limitaciones-y-fallos-conocidos).
