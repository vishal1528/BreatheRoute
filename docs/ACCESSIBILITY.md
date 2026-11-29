# Accessibility Conformance & Testing (WCAG 2.2 AA)

BreatheRoute is engineered for mobile and desktop accessibility across **6 languages** (`en`, `hi`, `ta`, `te`, `mr`, `ml`) and light, dark, reduced-motion, and Windows High Contrast (`forced-colors`) modes.

## Implemented WCAG 2.2 AA Controls

### 1. Keyboard Navigation & Focus Management
- **Skip Link**: Rendered at top of `App.tsx` (`<a className="skip-link" href="#main-content">`, localized across all 6 languages) and styled in [a11y.css](../frontend/src/styles/a11y.css) to reveal clearly at top-left on keyboard focus with `min-height: 44px`.
- **Step Transition Focus**: On step transitions (`Step 1` -> `Step 2` -> `Step 3`), [App.tsx](../frontend/src/App.tsx) moves focus cleanly to the active step heading (`#main-content .step-heading-target`, `tabIndex={-1}` on `<h2 id="plan-step-heading" className="sr-only step-heading-target">` and step headings in `LocationPicker` / `OnboardingForm`).
- **Dialog & Drawer Focus Trapping**: [useDialogFocusTrap.ts](../frontend/src/hooks/useDialogFocusTrap.ts) moves initial focus inside `ChatAssistant` and `SharePlanModal`, cycles `Tab` / `Shift+Tab` within focusable elements, closes on `Esc`, and restores focus to the opener button on close.
- **Native Interactive Controls**: Clickable drawer overlays use real `<button className="vayu-backdrop-scrim">` controls rather than clickable `<div>` elements (`ChatAssistant.tsx`), and tile grids in `AtAGlanceCard.tsx` use semantic `<ul>` / `<li>` lists.

### 2. Screen Reader Landmarks, Status & Error Associations
- **Live Announcements**: Asynchronous AQI and plan loading states render `aria-live="polite"` status skeletons (`SkeletonCards.tsx`), and voice unavailable notices use `role="status"`.
- **Error Identification (`aria-invalid` / `aria-describedby`)**:
  - Location input in [LocationPicker.tsx](../frontend/src/components/LocationPicker.tsx) binds `aria-invalid` and `aria-describedby="location-error-alert"` to the `role="alert"` error box.
  - Photo upload input in [VisionCheck.tsx](../frontend/src/components/VisionCheck.tsx) links `#vision-error-alert` (`role="alert"`).
  - Vayu input in [ChatAssistant.tsx](../frontend/src/components/ChatAssistant.tsx) links `#chat-error-alert` (`role="alert"`).
- **Non-Color Indicators**: AQI severity never relies on color alone — every banner displays numeric AQI, a text symbol badge, a localized CPCB category label, and accessible semicircle gauge `aria-label` text (`t.aqi.gaugeAriaTemplate`).

### 3. Contrast, Motion, High Contrast & Target Size
- **Color Contrast (`>= 4.5:1` Text, `>= 3:1` UI)**: Defined in [tokens.css](../frontend/src/styles/tokens.css) for both light mode and `@media (prefers-color-scheme: dark)` across `neutral` + all 6 CPCB AQI bands (`good`, `satisfactory`, `moderate`, `poor`, `very_poor`, `severe`), verified by [themeContrast.test.ts](../frontend/src/tests/themeContrast.test.ts).
- **Forced Colors Mode**: `@media (forced-colors: active)` in [a11y.css](../frontend/src/styles/a11y.css) adds explicit `ButtonText` and `Highlight` borders across cards, chips, tabs, buttons, modals, and the Vayu drawer.
- **Reduced Motion**: `@media (prefers-reduced-motion: reduce)` disables all transitions and keyframe animations on AQI gauges, impact bars, skeletons, and drawers.
- **Target Size (`>= 44x44px`)**: Interactive buttons (`btn`, `chip`, `tab-btn`, `step-btn`, `vayu-fab`, `skip-link`, Vayu header/read controls) maintain `min-height: 44px` on touch/desktop viewports.

## Automated Verification Checklist

1. **ESLint `jsx-a11y` Recommended Rules**: Enforced with zero warnings (`eslint . --max-warnings=0`) via [eslint.config.js](../frontend/eslint.config.js).
2. **Axe-Core (`vitest-axe`) Full-Screen & Multi-Language Audits**: [Accessibility.test.tsx](../frontend/src/tests/Accessibility.test.tsx) asserts zero axe violations across:
   - Full Step 1 -> Step 2 -> Step 3 flow plus focus transfer on step transitions.
   - Error states and normal states across English (`en`), Hindi (`hi`), and Tamil (`ta`).
   - Weekly Plan, Room/Sky Vision Check (normal and validation error), Share Modal, Loading Skeletons, and the Vayu drawer.

Run locally with:

```bash
cd frontend
npm run lint
npm run test:coverage
```
