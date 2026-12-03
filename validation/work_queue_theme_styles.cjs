'use strict';
const assert = require('node:assert/strict');

// Accepts an authenticated Work Queue page with populated fixtures.
async function verifyWorkQueueTheme(page, theme) {
  await page.evaluate(value => PqmThemeUI.apply(value), theme);
  assert.equal(await page.locator('html').getAttribute('data-theme'), theme);
  const eye = page.locator('#queueStatisticsVisibility');
  const gear = page.locator('.queue-display-settings summary');
  const menu = page.locator('.queue-display-options');
  const drawer = page.locator('#queueStatisticsFilterPanel');
  const expectToken = async (node, property, token, pseudo = null) => {
    const colors = await node.evaluate(async (element, {property, token, pseudo}) => {
      // Flush the style change and let any finite transition reach its final value.
      getComputedStyle(element, pseudo).getPropertyValue(property);
      const transitions = element.getAnimations().filter(animation => animation instanceof CSSTransition);
      await Promise.allSettled(transitions.map(animation => animation.finished));
      const probe = document.createElement('span');
      element.append(probe);
      probe.style.setProperty('color', `var(${token})`);
      const actual = getComputedStyle(element, pseudo).getPropertyValue(property);
      const expected = getComputedStyle(probe).color;
      const tokenDefined = Boolean(getComputedStyle(probe).getPropertyValue(token).trim());
      probe.remove();
      return {actual, expected, tokenDefined};
    }, {property, token, pseudo});
    assert(colors.tokenDefined, `${theme}: ${token} is undefined`);
    assert.equal(colors.actual, colors.expected, `${theme}: ${property} should resolve to ${token}`);
  };
  await page.mouse.move(2, 2);
  for (const control of [eye, gear]) {
    await expectToken(control, 'background-color', '--control-bg');
    await expectToken(control, 'color', '--ink');
  }
  for (const selector of ['.queue-statistics-trend', '.queue-statistics-distribution', '.queue-statistics-table td button']) {
    await expectToken(page.locator(selector).first(), 'background-color', '--surface');
  }
  await expectToken(page.locator('#queueStatisticsCard'), 'background-color', '--accent-panel');
  await expectToken(page.locator('.queue-statistics-table th').first(), 'background-color', '--soft');
  await expectToken(page.locator('.trend-line.trend-submitted'), 'stroke', '--chart-info');
  const chart = page.locator('#queueStatisticsTrendSvg');
  await chart.focus();
  await chart.press('ArrowRight');
  await expectToken(page.locator('#queueStatisticsTrendTooltip'), 'background-color', '--surface');
  await gear.hover();
  await expectToken(gear, 'background-color', '--control-hover');
  await expectToken(gear, 'background-color', '--surface', '::after');
  assert.equal(await gear.evaluate(el => getComputedStyle(el, '::after').visibility), 'visible');
  await page.mouse.down();
  await expectToken(gear, 'background-color', '--control-active');
  await page.mouse.up();
  await menu.waitFor();
  await expectToken(gear, 'background-color', '--control-active');
  await expectToken(menu, 'background-color', '--surface');
  await expectToken(menu, 'color', '--ink');
  await gear.click();
  await eye.focus();
  await page.keyboard.press('Tab');
  assert(await gear.evaluate(el => el.matches(':focus-visible')));
  await expectToken(gear, 'outline-color', '--focus-ring');
  await gear.press('Enter');
  await menu.waitFor();
  await gear.press('Enter');
  await eye.evaluate(el => { el.disabled = true; });
  await expectToken(eye, 'color', '--control-disabled');
  await eye.evaluate(el => { el.disabled = false; });
  await eye.click();
  assert.equal(await eye.getAttribute('aria-expanded'), 'false');
  await eye.click();
  await page.locator('#queueStatisticsFilterToggle').click();
  await expectToken(drawer, 'background-color', '--surface');
  // Shared filter sections are transparent over the already validated drawer surface.
  assert.equal(await drawer.locator('.queue-statistics-filter-section').first()
    .evaluate(node => getComputedStyle(node).backgroundColor), 'rgba(0, 0, 0, 0)');
  await page.locator('#queueStatisticsFilterClose').click();
  const scrollbar = await page.locator('.queue-distribution-rows').evaluate(el => getComputedStyle(el).scrollbarColor);
  assert.notEqual(scrollbar, 'auto', theme);
}

module.exports = {verifyWorkQueueTheme};
