import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:vehicle_predictive_maintenance_app/services/anomaly/anomaly_detector.dart';
import 'package:vehicle_predictive_maintenance_app/services/anomaly/vehicle_calibrator.dart';

/// Compara la recalibración de la aplicación con la de la evaluación (numpy):
/// mismas lecturas sanas y un reconstructor determinista (salida = 0.5 × entrada).
void main() {
  final base = AnomalyConfig.fromJson(File('assets/ml/vera_config.json').readAsStringSync());
  final fx = jsonDecode(File('test/fixtures/calibration_case.json').readAsStringSync()) as Map<String, dynamic>;
  List<double> nums(String k) => (fx[k] as List).map((e) => (e as num).toDouble()).toList();
  Float32List half(Float32List w) => Float32List.fromList([for (final v in w) 0.5 * v]);

  VehicleCalibrator loaded({double minHours = 5}) {
    final c = VehicleCalibrator(base, half, minHours: minHours);
    for (final s in fx['sesiones'] as List) {
      for (final r in s as List) {
        c.add((r as List).map((v) => (v as num).toDouble()).toList());
      }
      c.endSession();
    }
    return c;
  }

  test('exige cinco horas de operación sana por defecto', () {
    final c = loaded();
    expect(c.requiredReadings, 5 * 3600);
    expect(c.progress.isComplete, isFalse);
    expect(() => c.calibrate(), throwsStateError);
  });

  test('reproduce media, desviación, error de referencia y umbral de la evaluación', () {
    final cfg = loaded(minHours: 0.1).calibrate();
    final mean = nums('media'), scale = nums('escala'), ref = nums('error_referencia');
    for (var j = 0; j < base.signals.length; j++) {
      expect(cfg.mean[j], closeTo(mean[j], 1e-6 * (1 + mean[j].abs())), reason: base.signals[j]);
      expect(cfg.scale[j], closeTo(scale[j], 1e-6 * (1 + scale[j].abs())), reason: base.signals[j]);
      expect(cfg.referenceError[j], closeTo(ref[j], 1e-4 * (1 + ref[j].abs())), reason: base.signals[j]);
    }
    expect(cfg.threshold, closeTo((fx['umbral'] as num).toDouble(), 1e-4));
    expect(cfg.signals, base.signals);
    expect(cfg.persistence, base.persistence);
  });

  test('la configuración recalibrada alimenta al detector en línea', () {
    final cfg = loaded(minHours: 0.1).calibrate();
    final det = AnomalyDetector(cfg, half);
    final first = (fx['sesiones'] as List).first as List;
    AnomalyResult? last;
    for (final r in first) {
      last = det.add((r as List).map((v) => (v as num).toDouble()).toList()) ?? last;
    }
    expect(last, isNotNull);
    expect(last!.score, lessThan(cfg.threshold * 2));
  });

  test('percentil equivalente a numpy', () {
    expect(percentile([1, 2, 3, 4], 50), 2.5);
    expect(percentile([10], 99), 10);
    expect(percentile([0, 10], 99), closeTo(9.9, 1e-12));
  });
}
