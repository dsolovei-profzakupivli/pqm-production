const assert = require('node:assert/strict');

async function verifyWinterSnowman(page) {
  const viewport = page.viewportSize();
  await page.setViewportSize({width:1960,height:1080});
  await page.waitForLoadState('networkidle');
  const snow = page.locator('#winter-snowman');
  const frame = value => page.waitForFunction(value =>
    document.querySelector('#winter-snowman')?.dataset.frame === String(value),value);
  const navGeometry = () => page.evaluate(() =>
    [...document.querySelectorAll('.topbar,#mainNav,.topbar button,#winter-snowman')]
      .map(el=>el.getBoundingClientRect().toJSON()));
  await frame(1);
  const rect = await snow.boundingBox();
  const bell = page.locator('#messagesNav');
  const bellRect = await bell.boundingBox();
  assert.equal(rect.width,80);
  assert.equal(rect.x,bellRect.x-131);
  assert.ok(Math.abs(rect.y+rect.height-bellRect.y-bellRect.height-27.6)<.02);
  const before = await navGeometry();
  await snow.hover();
  await frame(10);
  await page.evaluate(()=>{
    const snow = document.querySelector('#winter-snowman');
    const frames = [];
    const observer = new MutationObserver(()=>frames.push(Number(snow.dataset.frame)));
    observer.observe(snow,{attributes:true,attributeFilter:['data-frame']});
    window.readSnowmanFrames = () => {
      observer.disconnect();
      return frames;
    };
  });
  await snow.click();
  await frame(6);
  assert.deepEqual(await navGeometry(),before);
  await bell.click({trial:true});
  await page.locator('#queueStatisticsFilterToggle').click();
  await page.locator('#queueStatisticsFilterPanel').waitFor();
  await page.locator('#queueStatisticsFilterClose').click();
  await frame(1);
  assert.deepEqual(await page.evaluate(()=>window.readSnowmanFrames()),
    [2,8,9,3,4,5,6,7,6,5,4,3,9,8,2,1]);
  for(const key of ['Enter','Space']){
    await snow.press(key);
    await frame(8);
    await frame(1);
  }
  await page.emulateMedia({reducedMotion:'reduce'});
  await snow.hover();
  await snow.click();
  await frame(10);
  await page.waitForTimeout(300);
  assert.equal(await snow.getAttribute('data-frame'),'10');
  await page.locator('#accountSettingsBtn').click();
  await page.locator('#accountSettingsDialog').waitFor();
  await page.locator('#accountSettingsClose').click();
  await page.setViewportSize({width:900,height:850});
  await snow.waitFor({state:'hidden'});
  await page.mouse.move(15,220);
  await page.setViewportSize({width:1960,height:1080});
  await frame(1);
  await page.setViewportSize(viewport);
  await page.emulateMedia({reducedMotion:'no-preference'});
}

module.exports = {verifyWinterSnowman};
