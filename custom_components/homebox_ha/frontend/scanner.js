// Reading QR codes and barcodes in the browser, loaded only when someone
// scans. Pictures are decoded here and never leave the device.

let loading;

// The vendored decoder sets a global rather than exporting anything
function library() {
  loading ||= import("./vendor/zxing.min.js").then(() => globalThis.ZXing);
  loading.catch(() => (loading = null));
  return loading;
}

const rotate = (gray, width, height) => {
  const turned = new Uint8ClampedArray(gray.length);
  for (let y = 0; y < height; y++)
    for (let x = 0; x < width; x++) turned[x * height + height - 1 - y] = gray[y * width + x];
  return turned;
};

function greyscale(source, sx, sy, sw, sh, longest) {
  const scale = Math.min(1, longest / Math.max(sw, sh));
  const width = Math.round(sw * scale);
  const height = Math.round(sh * scale);
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  ctx.fillStyle = "#fff"; // a transparent picture would otherwise read as black
  ctx.fillRect(0, 0, width, height);
  ctx.drawImage(source, sx, sy, sw, sh, 0, 0, width, height);
  const { data } = ctx.getImageData(0, 0, width, height);
  const gray = new Uint8ClampedArray(width * height);
  for (let i = 0; i < gray.length; i++)
    gray[i] = (data[i * 4] * 306 + data[i * 4 + 1] * 601 + data[i * 4 + 2] * 117) >> 10;
  return { gray, width, height };
}

export async function decoder() {
  const Z = await library();
  const F = Z.BarcodeFormat;
  const reader = new Z.MultiFormatReader();
  reader.setHints(
    new Map([
      [Z.DecodeHintType.TRY_HARDER, true],
      [Z.DecodeHintType.POSSIBLE_FORMATS, [F.QR_CODE, F.DATA_MATRIX, F.EAN_13, F.EAN_8, F.UPC_A, F.UPC_E, F.CODE_128, F.CODE_39]],
    ])
  );

  const attempt = (gray, width, height, Binarizer) => {
    try {
      const result = reader.decodeWithState(
        new Z.BinaryBitmap(new Binarizer(new Z.RGBLuminanceSource(gray, width, height)))
      );
      return { text: result.getText(), weak: result.getBarcodeFormat() === F.CODE_39 };
    } catch {
      return null; // nothing readable
    } finally {
      reader.reset();
    }
  };

  // Barcodes are read along rows, so a sideways one needs turning
  const read = ({ gray, width, height }, turn) =>
    turn ? [rotate(gray, width, height), height, width] : [gray, width, height];

  return {
    // One quick look at a video frame, alternating which way up
    frame(video, turn) {
      const picture = greyscale(video, 0, 0, video.videoWidth, video.videoHeight, 1280);
      const [gray, width, height] = read(picture, turn);
      return attempt(gray, width, height, Z.HybridBinarizer) || attempt(gray, width, height, Z.GlobalHistogramBinarizer);
    },

    // A still photo gets every chance: several sizes, the middle, both ways up
    async photo(image) {
      const w = image.naturalWidth;
      const h = image.naturalHeight;
      const middle = [w / 5, h / 5, (w * 3) / 5, (h * 3) / 5];
      const tries = [[[0, 0, w, h], 1600], [[0, 0, w, h], 1000], [[0, 0, w, h], 600], [middle, 1200], [[0, 0, w, h], 2600]];
      for (const [area, longest] of tries) {
        const picture = greyscale(image, ...area, longest);
        for (const turn of [false, true]) {
          const [gray, width, height] = read(picture, turn);
          for (const Binarizer of [Z.HybridBinarizer, Z.GlobalHistogramBinarizer]) {
            const found = attempt(gray, width, height, Binarizer);
            if (found) return found.text;
          }
          await new Promise((resolve) => setTimeout(resolve)); // keep the page alive
        }
      }
      return null;
    },
  };
}
