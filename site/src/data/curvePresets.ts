// The four named temperature curves, as [temperature in °C, fan speed in %].
// Keep in sync with the preset buttons in modules/temperature_curve.yaml and
// the `values` table in modules/temperature_curve_per_fan_channel.yaml.
export interface CurvePreset {
  name: string;
  points: [number, number][];
}

export const curvePresets: CurvePreset[] = [
  { name: 'Silent', points: [[20, 0], [25, 20], [35, 40], [45, 60], [55, 80]] },
  { name: 'Balanced', points: [[20, 0], [25, 25], [30, 50], [40, 75], [50, 100]] },
  { name: 'Aggressive', points: [[20, 0], [22, 30], [28, 60], [35, 85], [40, 100]] },
  { name: 'Server', points: [[15, 20], [20, 30], [25, 50], [30, 75], [35, 100]] },
];
