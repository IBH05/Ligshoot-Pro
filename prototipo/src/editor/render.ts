import { inpaint, strokeMask } from "./inpaint";
import { bounds, brushRadius, hides, stepRadius, textSize, type Box, type Item } from "./model";

type Context = CanvasRenderingContext2D;

function arrow(context: Context, item: Item) {
  const [[x1, y1], [x2, y2]] = item.points;
  const angle = Math.atan2(y2 - y1, x2 - x1);
  const head = Math.min(12 + item.width * 3, Math.hypot(x2 - x1, y2 - y1));
  context.beginPath();
  context.moveTo(x1, y1);
  context.lineTo(x2 - Math.cos(angle) * head * 0.7, y2 - Math.sin(angle) * head * 0.7);
  context.stroke();
  context.beginPath();
  context.moveTo(x2, y2);
  for (const side of [-1, 1]) {
    context.lineTo(
      x2 - Math.cos(angle + side * 0.45) * head,
      y2 - Math.sin(angle + side * 0.45) * head,
    );
  }
  context.closePath();
  context.fill();
}

/** Bloques de color a partir de la imagen original (no de lo ya dibujado). */
function pixelate(context: Context, base: CanvasImageSource, item: Item) {
  const box = bounds(item);
  const x = Math.round(box.x);
  const y = Math.round(box.y);
  const width = Math.round(box.width);
  const height = Math.round(box.height);
  if (width < 1 || height < 1) return;
  const block = 6 + item.width * 2;
  const small = document.createElement("canvas");
  small.width = Math.max(1, Math.floor(width / block));
  small.height = Math.max(1, Math.floor(height / block));
  small.getContext("2d")!.drawImage(base, x, y, width, height, 0, 0, small.width, small.height);
  context.imageSmoothingEnabled = false;
  context.drawImage(small, x, y, width, height);
  context.imageSmoothingEnabled = true;
}

/** Reduce mucho y vuelve a ampliar: solo quedan manchas de color. */
function blur(context: Context, base: CanvasImageSource, item: Item) {
  const box = bounds(item);
  const x = Math.round(box.x);
  const y = Math.round(box.y);
  const width = Math.round(box.width);
  const height = Math.round(box.height);
  if (width < 1 || height < 1) return;
  const factor = 6 + item.width * 2;
  const small = document.createElement("canvas");
  small.width = Math.max(1, Math.floor(width / factor));
  small.height = Math.max(1, Math.floor(height / factor));
  const reduced = small.getContext("2d")!;
  reduced.imageSmoothingQuality = "high"; // promedia en vez de saltarse píxeles
  reduced.drawImage(base, x, y, width, height, 0, 0, small.width, small.height);
  context.imageSmoothingQuality = "high";
  context.drawImage(small, x, y, width, height);
}

const erased = new WeakMap<HTMLCanvasElement, { key: string; image: HTMLCanvasElement }>();

/** La base con los trazos del borrador ya rellenados; se rehace solo si cambian. */
function withoutErased(base: HTMLCanvasElement, items: Item[]) {
  const strokes = items.filter((i) => i.kind === "erase");
  if (!strokes.length) return base;
  const key = JSON.stringify(strokes.map((s) => [s.points, s.width]));
  const known = erased.get(base);
  if (known?.key === key) return known.image;
  const image = document.createElement("canvas");
  image.width = base.width;
  image.height = base.height;
  const context = image.getContext("2d", { willReadFrequently: true })!;
  context.drawImage(base, 0, 0);
  for (const stroke of strokes) {
    const radius = brushRadius(stroke.width);
    const box = bounds(stroke); // ya incluye el radio
    const x = Math.max(0, Math.floor(box.x) - 4);
    const y = Math.max(0, Math.floor(box.y) - 4);
    const width = Math.min(base.width, Math.ceil(box.x + box.width) + 4) - x;
    const height = Math.min(base.height, Math.ceil(box.y + box.height) + 4) - y;
    if (width < 1 || height < 1) continue;
    const pixels = context.getImageData(x, y, width, height);
    const points = stroke.points.map(([px, py]) => [px - x, py - y] as [number, number]);
    inpaint(pixels.data, width, height, strokeMask(width, height, points, radius));
    context.putImageData(pixels, x, y);
  }
  erased.set(base, { key, image });
  return image;
}

function draw(context: Context, base: CanvasImageSource, item: Item) {
  const box = bounds(item);
  context.strokeStyle = context.fillStyle = item.color;
  context.lineWidth = item.width;
  context.lineCap = context.lineJoin = "round";
  switch (item.kind) {
    case "arrow":
      arrow(context, item);
      break;
    case "line":
      context.beginPath();
      context.moveTo(...item.points[0]);
      context.lineTo(...item.points[1]);
      context.stroke();
      break;
    case "rect":
      context.strokeRect(box.x, box.y, box.width, box.height);
      break;
    case "ellipse":
      context.beginPath();
      context.ellipse(
        box.x + box.width / 2, box.y + box.height / 2,
        box.width / 2, box.height / 2, 0, 0, Math.PI * 2,
      );
      context.stroke();
      break;
    case "pen":
      context.beginPath();
      item.points.forEach(([x, y], i) => (i ? context.lineTo(x, y) : context.moveTo(x, y)));
      context.stroke();
      break;
    case "highlight":
      context.globalCompositeOperation = "multiply";
      context.fillRect(box.x, box.y, box.width, box.height);
      context.globalCompositeOperation = "source-over";
      break;
    case "redact":
      // A píxeles enteros y opaco: no puede quedar un borde que deje leer.
      context.fillRect(
        Math.floor(box.x), Math.floor(box.y),
        Math.ceil(box.x + box.width) - Math.floor(box.x),
        Math.ceil(box.y + box.height) - Math.floor(box.y),
      );
      break;
    case "pixelate":
      pixelate(context, base, item);
      break;
    case "blur":
      blur(context, base, item);
      break;
    case "text": {
      const size = textSize(item.width);
      context.font = `600 ${size}px "Segoe UI", system-ui, sans-serif`;
      context.textBaseline = "top";
      (item.text ?? "").split("\n").forEach((line, i) => {
        context.fillText(line, box.x, box.y + i * size * 1.25);
      });
      break;
    }
    case "step": {
      const radius = stepRadius(item.width);
      const [x, y] = item.points[0];
      context.beginPath();
      context.arc(x, y, radius, 0, Math.PI * 2);
      context.fill();
      context.fillStyle = item.color === "#ffffff" ? "#111111" : "#ffffff";
      context.font = `700 ${radius}px "Segoe UI", system-ui, sans-serif`;
      context.textAlign = "center";
      context.textBaseline = "middle";
      context.fillText(String(item.step), x, y);
      context.textAlign = "start";
      break;
    }
  }
}

/** La parte `view` de la imagen anotada; lo mismo que se ve es lo que se exporta. */
export function render(context: Context, base: HTMLCanvasElement, items: Item[], view: Box) {
  const clean = withoutErased(base, items);
  context.setTransform(1, 0, 0, 1, -view.x, -view.y);
  context.clearRect(view.x, view.y, view.width, view.height);
  context.drawImage(clean, 0, 0);
  // Las censuras van antes que el resto: nada dibujado antes puede destaparlas.
  for (const item of items.filter(hides)) draw(context, clean, item);
  for (const item of items.filter((i) => !hides(i))) draw(context, clean, item);
}
