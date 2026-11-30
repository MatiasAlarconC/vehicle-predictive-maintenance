# Experimentos de Seminario de Investigación II

Código que produce los resultados del artículo. Los datos (EngineFaultDB, carOBD y OBD-II de Barreto) se descargan de sus fuentes públicas a `data/` y no se versionan.

| Script | Qué hace |
|---|---|
| `clasificacion.py` | Cota de exactitud de EngineFaultDB y comparación de once clasificadores con pruebas de Cochran y McNemar |
| `agrupada.py` | Validación agrupada por punto de operación |
| `impacto.py`, `costo_explic.py` | Impacto de las fallas, decisión sensible al costo, SHAP y LIME |
| `detectores.py`, `evaluar.py` | Entrenamiento y evaluación de los detectores de anomalías sobre carOBD |
| `barreto.py` | Validez de los DTC como etiqueta en la flota de Barreto |
| `tflite_sim.py` | Conversión a TensorFlow Lite y verificación con el emulador del ELM327 |
| `detector_en_linea.py`, `elm327.py` | Detector en línea y emulador del adaptador |
| `robustez.py`, `robustez_todo.sh` | E9: variación del detector entre semillas y con ventanas de 40, 60 y 120 s |
| `calibracion.py` | E10: detector sin recalibrar con los rangos de cada vehículo de la flota y horas de operación sana necesarias para recalibrarlo |
| `exportar_calibracion.py` | Caso de prueba que compara la recalibración de la aplicación (`VehicleCalibrator`) con la de numpy |
| `figuras.py`, `fig_alerta.py`, `fig_calibracion.py` | Figuras del artículo |

`results/` contiene las tablas y resúmenes generados y `models/` el detector convertido que usa la aplicación.
