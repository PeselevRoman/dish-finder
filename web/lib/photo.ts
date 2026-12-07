export interface PhotoFields {
  photo_url: string | null;
  photo_credit: string | null;
  photo_credit_url: string | null;
}

export interface PhotoView {
  src: string | null;
  credit: { text: string; href: string } | null;
  label: "Illustrative photo";
}

function isHttps(url: string | null | undefined): url is string {
  return typeof url === "string" && url.startsWith("https://") && url.length > "https://".length;
}

export function photoView(dish: PhotoFields | null | undefined): PhotoView {
  const src = isHttps(dish?.photo_url) ? dish.photo_url : null;
  const text = dish?.photo_credit?.trim() ?? "";
  const href = dish?.photo_credit_url;
  const credit = src && text && isHttps(href) ? { text, href } : null;
  return { src, credit, label: "Illustrative photo" };
}
