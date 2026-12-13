import puppeteer from 'puppeteer';

async function test() {
  console.log('Launching browser...');
  try {
    const browser = await puppeteer.launch({
      headless: true,
      args: ['--no-sandbox', '--disable-setuid-sandbox']
    });
    console.log('Browser launched successfully!');
    const page = await browser.newPage();
    console.log('New page created');
    await page.goto('https://google.com');
    console.log('Navigated to Google');
    const title = await page.title();
    console.log('Page title:', title);
    await browser.close();
    console.log('Test passed!');
  } catch (e) {
    console.log('Error:', e.message);
  }
}

test();
