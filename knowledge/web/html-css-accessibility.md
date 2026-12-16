# HTML, CSS, Responsive Design, and Accessibility

## Semantic HTML
Use elements according to meaning: headings for hierarchy, `nav` for navigation, `main` for primary content, `button` for actions, `a` for navigation, `form` for input, and labels for form controls. A page should have a meaningful title, language, and logical heading structure.

## Forms
Associate every control with a label. Use suitable input types and browser validation where helpful. Explain errors in text and connect them to controls with `aria-describedby`. Preserve entered values after validation errors.

## CSS fundamentals
The cascade combines origin, importance, specificity, and source order. The box model includes content, padding, border, and margin. Use `box-sizing: border-box` consistently. Flexbox handles one-dimensional layout; Grid handles two-dimensional layout. Avoid fixed widths that break on smaller screens.

## Responsive design
Start with a layout that works at narrow widths, then add breakpoints when the content needs them. Use relative sizing, fluid typography, responsive images, and flexible grids. Test zoom, long text, keyboard navigation, and both portrait and landscape.

## Accessibility
Aim for WCAG-aligned contrast, keyboard access, visible focus, meaningful alternative text, reduced-motion support, semantic controls, and clear error messages. Do not use color alone to convey meaning. Use ARIA only when native HTML cannot express the needed semantics.

## Example responsive layout
```css
* { box-sizing: border-box; }
.page-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(16rem, 22rem);
  gap: 1.5rem;
}
@media (max-width: 48rem) {
  .page-grid { grid-template-columns: 1fr; }
}
```

## Performance
Optimize image dimensions and formats, lazy-load below-the-fold media, minimize render-blocking resources, avoid unnecessary JavaScript, and measure Core Web Vitals. Prefer stable layouts that avoid content shifts. Test on slower devices and networks.

## Safe DOM updates
Use `textContent`, `createElement`, and controlled attributes for untrusted data. Avoid building HTML strings from user content. If rich HTML is necessary, use a well-maintained sanitizer and a strict allowlist.
