import 'dart:math' as math;
import 'dart:typed_data';

import 'anomaly_detector.dart';

/// Estado de la calibración de un vehículo nuevo.
class CalibrationProgress {
  final int readings; // lecturas sanas acumuladas
  final int required; // lecturas necesarias (horas mínimas × 3600 a 1 Hz)

  const CalibrationProgress(this.readings, this.required);

  double get fraction => required == 0 ? 1 : math.min(1, readings / required);
  bool get isComplete => readings >= required;
  Duration get remaining => Duration(seconds: math.max(0, required - readings));
}

/// Recalibra el detector para un vehículo distinto del de entrenamiento sin
/// reentrenar la red (experimento E10 del artículo).
///
/// Con las lecturas de operación sana del vehículo recalcula, como en la
/// evaluación en Python (`ml/si2/calibracion.py`):
///  1. la media y la desviación de cada señal (estandarización);
///  2. el error de referencia de cada señal, percentil 99 del error de
///     reconstrucción por ventana;
///  3. el umbral, percentil 99 del puntaje s = max_j(e_j / ē_j).
///
/// El experimento E10 muestra que con menos de una hora las falsas alarmas
/// superan las cinco por hora y que con cinco horas bajan de 0.5 por hora, por
/// lo que [minHours] es 5 por defecto.
class VehicleCalibrator {
  final AnomalyConfig base;
  final WindowReconstructor reconstruct;
  final double minHours;
  final int sampleRateHz;

  final List<Float64List> _readings = [];
  final List<int> _sessionStarts = [0];

  VehicleCalibrator(this.base, this.reconstruct, {this.minHours = 5, this.sampleRateHz = 1});

  int get requiredReadings => (minHours * 3600 * sampleRateHz).ceil();

  CalibrationProgress get progress => CalibrationProgress(_readings.length, requiredReadings);

  /// Agrega una lectura sana (valores físicos en el orden de `base.signals`).
  void add(List<double> reading) {
    if (reading.length != base.signals.length) {
      throw ArgumentError('Se esperaban ${base.signals.length} señales y llegaron ${reading.length}');
    }
    _readings.add(Float64List.fromList(reading));
  }

  /// Marca el fin de un viaje: las ventanas no cruzan de un viaje al siguiente.
  void endSession() {
    if (_sessionStarts.last != _readings.length) _sessionStarts.add(_readings.length);
  }

  void reset() {
    _readings.clear();
    _sessionStarts
      ..clear()
      ..add(0);
  }

  /// Devuelve la configuración recalibrada. Lanza [StateError] si todavía no
  /// se reunieron las horas mínimas, salvo que [force] sea verdadero.
  AnomalyConfig calibrate({bool force = false}) {
    if (!progress.isComplete && !force) {
      throw StateError('Faltan ${progress.remaining.inMinutes} minutos de operación sana para calibrar');
    }
    final f = base.signals.length;
    final n = _readings.length;
    if (n < base.window) {
      throw StateError('Se necesitan al menos ${base.window} lecturas');
    }
    // 1. Media y desviación (poblacional, como numpy) de cada señal.
    final mean = List<double>.filled(f, 0);
    final scale = List<double>.filled(f, 0);
    for (final r in _readings) {
      for (var j = 0; j < f; j++) {
        mean[j] += r[j];
      }
    }
    for (var j = 0; j < f; j++) {
      mean[j] /= n;
    }
    for (final r in _readings) {
      for (var j = 0; j < f; j++) {
        final d = r[j] - mean[j];
        scale[j] += d * d;
      }
    }
    for (var j = 0; j < f; j++) {
      scale[j] = math.sqrt(scale[j] / n) + 1e-6;
    }
    // 2. Error de reconstrucción por señal en cada ventana de cada viaje.
    final w = base.window;
    final errors = <Float64List>[];
    final bounds = [..._sessionStarts.where((s) => s < n), n];
    for (var b = 0; b + 1 < bounds.length; b++) {
      final start = bounds[b], end = bounds[b + 1];
      for (var stop = start + w; stop <= end; stop += base.step) {
        final input = Float32List(w * f);
        for (var t = 0; t < w; t++) {
          final r = _readings[stop - w + t];
          for (var j = 0; j < f; j++) {
            input[t * f + j] = (r[j] - mean[j]) / scale[j];
          }
        }
        final output = reconstruct(input);
        final e = Float64List(f);
        for (var j = 0; j < f; j++) {
          var acc = 0.0;
          for (var t = 0; t < w; t++) {
            final d = input[t * f + j] - output[t * f + j];
            acc += d * d;
          }
          e[j] = acc / w;
        }
        errors.add(e);
      }
    }
    if (errors.isEmpty) {
      throw StateError('Ningún viaje tiene ${base.window} lecturas seguidas');
    }
    final reference = [
      for (var j = 0; j < f; j++) math.max(percentile([for (final e in errors) e[j]], 99), 1e-12)
    ];
    // 3. Umbral: percentil 99 del puntaje en las mismas ventanas sanas.
    final scores = [
      for (final e in errors) [for (var j = 0; j < f; j++) e[j] / reference[j]].reduce(math.max)
    ];
    return AnomalyConfig(
      signals: base.signals,
      labels: base.labels,
      mean: mean,
      scale: scale,
      referenceError: reference,
      threshold: percentile(scores, 99),
      persistence: base.persistence,
      window: base.window,
      step: base.step,
    );
  }
}

/// Percentil con interpolación lineal (equivalente a `numpy.percentile`).
double percentile(List<double> values, double q) {
  if (values.isEmpty) throw ArgumentError('Lista vacía');
  final s = [...values]..sort();
  final pos = (s.length - 1) * q / 100;
  final lo = pos.floor(), hi = pos.ceil();
  return s[lo] + (s[hi] - s[lo]) * (pos - lo);
}
