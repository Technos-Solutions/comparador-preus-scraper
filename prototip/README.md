# Prototip del comparador (només a la branca)

Pàgina publicada: https://claude.ai/artifact/84mHJg4RtXoUCiEfTRhVXV

Com es regenera amb les dades d'una cadena nova:
1. Llançar `debug_gemini_genai.yml` a la branca amb el pas `python debug_export_prototip.py`
   (només lectura). El registre porta les dades entre `###INICI_B64###` i `###FI_B64###` (gzip + base64).
2. Descodificar-les a `dades.json` i executar `python prototip/build_data.py dades.json` (genera
   `data.json` al costat de l'script).
3. Substituir `__DATA__` de `plantilla.html` pel contingut de `data.json` (canviant `<` per `\u003c`)
   i publicar el resultat a la mateixa URL.
