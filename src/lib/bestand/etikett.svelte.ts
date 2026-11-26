// Etikett: Text nur beim Draufzeigen. Eine Stelle, die Position und Inhalt hält.
class Etikett {
  html = $state('');
  x = $state(0);
  y = $state(0);
  sichtbar = $state(false);
  #uhr = 0;

  zeigen(html: string, x: number, y: number, sofort = false) {
    clearTimeout(this.#uhr);
    const los = () => {
      this.html = html;
      this.x = x;
      this.y = y;
      this.sichtbar = true;
    };
    if (sofort) los();
    else this.#uhr = window.setTimeout(los, 260);
  }

  verbergen() {
    clearTimeout(this.#uhr);
    this.sichtbar = false;
  }
}

export const etikett = new Etikett();
