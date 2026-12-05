import type { Point } from "../api/geo";

/** Карта в jsdom не рисуется (нет WebGL). Подмена: маркер текстом и кнопка «клик по карте». */
export function MapPickerMock({
  point,
  onChange,
}: {
  point: Point | null;
  onChange?: (p: Point) => void;
}) {
  return (
    <div>
      <span data-testid="marker">
        {point ? `${point.lat},${point.lon}` : "нет точки"}
      </span>
      {onChange && (
        <button
          type="button"
          onClick={() => onChange({ lat: 43.25, lon: 76.9 })}
        >
          клик по карте
        </button>
      )}
    </div>
  );
}
