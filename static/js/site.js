document.addEventListener("submit", () => {
    sessionStorage.setItem("scroll", JSON.stringify({ path: location.pathname, y: window.scrollY }));
});

const saved = JSON.parse(sessionStorage.getItem("scroll") || "null");
sessionStorage.removeItem("scroll");
if (saved && saved.path === location.pathname) {
    window.scrollTo(0, saved.y);
}

const firstError = document.querySelector(".errorlist");
if (firstError) {
    const box = firstError.getBoundingClientRect();
    if (box.top < 0 || box.bottom > window.innerHeight) {
        firstError.scrollIntoView({ behavior: "smooth", block: "center" });
    }
    const field = firstError.closest(".form-field") || firstError.nextElementSibling;
    const input = field && field.querySelector("input, textarea, select");
    if (input) input.focus({ preventScroll: true });
}
