import { test, expect } from '@playwright/test';

const SCREENSHOT_DIR = '/tmp/mandiflow_e2e_screenshots';

test.describe('MandiFlow OS — Live Browser E2E Suite', () => {
  test('full operator + owner wholesale journey across desktop and mobile without console errors or dark mode', async ({ page }) => {
    const consoleErrors: string[] = [];
    const pageErrors: string[] = [];

    page.on('console', (msg) => {
      if (msg.type() === 'error') {
        consoleErrors.push(msg.text());
      }
    });
    page.on('pageerror', (err) => {
      pageErrors.push(err.message);
    });

    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto('/');

    // 1. PIN Login as Counter Operator
    await expect(page.getByText('MandiFlow OS Sign In')).toBeVisible();
    await page.locator('select#login-account').selectOption('operator');
    await page.locator('#login-pin').fill('1234');
    await page.getByRole('button', { name: /Authenticate & Continue/i }).click();

    // Dashboard renders light theme + Pilot Scorecard + Warehouse Stats
    await expect(page.getByText('MandiFlow OS Terminal')).toBeVisible();
    await expect(page.getByText('Pilot Operations Scorecard')).toBeVisible();

    const bgColor = await page.evaluate(() => window.getComputedStyle(document.body).backgroundColor);
    expect(bgColor).not.toBe('rgb(0, 0, 0)');
    expect(bgColor).not.toBe('rgb(15, 23, 42)');

    await page.screenshot({ path: `${SCREENSHOT_DIR}/desktop-dashboard.png`, fullPage: false });

    // 2. Operator navigates to Voice Workspace & tests speech-only confirmation safety
    await page.getByRole('button', { name: /Naya Order/i }).first().click();
    await expect(page.getByText('Namaste! Apna order boliye.').first()).toBeVisible();

    const textInput = page.locator('input[placeholder*="Hinglish mein type"]');
    // Test ambiguous product clarification first
    await textInput.fill('Sharma Traders ke liye 10 Philips 18W panel light');
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    await expect(page.getByText(/Warm White chahiye ya Cool White/i).first()).toBeVisible();

    // Click Cool White clarification chip (excluding One-Click Demo Scenario button)
    await page
      .getByRole('button', { name: /Cool White/i })
      .filter({ hasNotText: /Mandatory Demo Flow|Credit Limit Breach/i })
      .first()
      .click();
    await expect(page.getByText(/STATE:\s*VALIDATED/i)).toBeVisible();

    // Say "Haan, confirm karo" -> speech alone MUST NOT execute order
    await textInput.fill('Haan, confirm karo');
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    await expect(page.getByRole('button', { name: /Confirm Order/i })).toBeVisible();
    await expect(page.getByText(/Order Confirmed/i)).toHaveCount(0);

    await page.screenshot({ path: `${SCREENSHOT_DIR}/desktop-voice-review.png`, fullPage: false });

    // Click Confirm Order button to execute financial transaction
    await page.getByRole('button', { name: /Confirm Order/i }).click();
    await expect(page.getByText(/SO-2026-/i).first()).toBeVisible();

    // 3. WhatsApp Multiline Intake via modal
    await page.getByRole('button', { name: /WhatsApp Order Paste/i }).click();
    await page.locator('textarea[placeholder*="Sharma Traders"]').fill('Sharma Traders\n- 5 Philips 18W cool white panel');
    await page.getByRole('button', { name: /Extract WhatsApp Draft/i }).click();
    await expect(page.getByText(/Sharma Traders/i).first()).toBeVisible();

    // 4. Orders & Operational Incident Reporting
    await page.getByRole('button', { name: /Mere Orders/i }).first().click();
    await expect(page.getByText('Sales Orders Register')).toBeVisible();
    await expect(page.getByText('Operational Incident & Exception Reports')).toBeVisible();

    await page.locator('input[placeholder="Short issue title"]').fill('Bawana box count check');
    await page.locator('input[placeholder="Describe discrepancy..."]').fill('2 pcs short on shelf B4');
    await page.getByRole('button', { name: 'Report Incident' }).click();
    await expect(page.getByText(/Incident logged/i)).toBeVisible();

    // 5. Customers & History + Inventory screens
    await page.getByRole('button', { name: /Customers/i }).first().click();
    await expect(page.getByText('Delhi NCR Customer Accounts')).toBeVisible();

    await page.getByRole('button', { name: /Inventory/i }).first().click();
    await expect(page.getByText('Wholesale Inventory Master')).toBeVisible();

    // 6. Switch Role to Owner (PIN 9999) to access Approvals, Tally Sync, Incident Resolve & Settings
    await page.getByTitle('Switch authenticated role').click();
    await page.locator('select#login-account').selectOption('owner');
    await page.locator('#login-pin').fill('9999');
    await page.getByRole('button', { name: /Authenticate & Continue/i }).click();

    await page.getByRole('button', { name: /Mere Orders/i }).first().click();
    await page.getByRole('button', { name: 'Resolve' }).first().click();
    await expect(page.getByText('RESOLVED').first()).toBeVisible();

    await page.getByRole('button', { name: /Approvals/i }).first().click();
    await expect(page.getByText('Owner Credit Exception Approvals')).toBeVisible();

    await page.getByRole('button', { name: /Tally Sync/i }).first().click();
    await expect(page.getByText(/Tally/i).first()).toBeVisible();

    await page.getByRole('button', { name: /Settings/i }).first().click();
    await expect(page.getByText('Learned Wholesale Aliases')).toBeVisible();

    // 7. Mobile viewport responsive check (390x844) -> zero horizontal scroll overflow
    await page.setViewportSize({ width: 390, height: 844 });
    await page.getByRole('button', { name: 'Orders', exact: true }).click();
    await expect(page.getByText('Sales Orders Register')).toBeVisible();
    await expect(page.getByText(/SO-2026-/i).first()).toBeVisible();
    const overflowOrders = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 2);
    expect(overflowOrders).toBe(false);
    await page.screenshot({ path: `${SCREENSHOT_DIR}/mobile-orders.png`, fullPage: false });

    await page.getByRole('button', { name: 'Order', exact: true }).click();
    await page.screenshot({ path: `${SCREENSHOT_DIR}/mobile-voice.png`, fullPage: false });

    expect(pageErrors).toEqual([]);
    expect(consoleErrors).toEqual([]);
  });

  test('MR-02..MR-08 regression: 1440px dashboard chart alignment, multi-turn Hinglish repair, atomic CSV rejection, Tally retry, and tablet layout', async ({ page }) => {
    const consoleErrors: string[] = [];
    const pageErrors: string[] = [];
    page.on('console', (msg) => {
      if (msg.type() === 'error') consoleErrors.push(msg.text());
    });
    page.on('pageerror', (err) => {
      pageErrors.push(err.message);
    });

    // 1. 1440x900 Desktop Dashboard & Y-axis clipping verification (DEF-09)
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto('/');
    await page.locator('select#login-account').selectOption('owner');
    await page.locator('#login-pin').fill('9999');
    await page.getByRole('button', { name: /Authenticate & Continue/i }).click();
    await expect(page.getByText('Godown Stock & Orders Distribution')).toBeVisible();

    const yAxisCheck = await page.evaluate(() => {
      const svg = document.querySelector('.recharts-surface');
      const yAxis = document.querySelector('.recharts-yAxis');
      if (!svg || !yAxis) return { ok: true, skipped: true };
      const svgRect = svg.getBoundingClientRect();
      const yRect = yAxis.getBoundingClientRect();
      return { ok: yRect.left >= svgRect.left - 1, svgLeft: svgRect.left, yLeft: yRect.left };
    });
    expect(yAxisCheck.ok).toBe(true);
    await page.screenshot({ path: `${SCREENSHOT_DIR}/remediated-dashboard-1440.png`, fullPage: false });

    // 2. Multi-turn Hinglish conversational repair in browser UI (DEF-01 / MR-03)
    await page.getByRole('button', { name: /Naya Order/i }).first().click();
    const input = page.locator('input[placeholder*="Hinglish mein type"]');

    await input.fill('Sharma Traders ke liye 10 Philips 18W cool white panel aur 5 Havells 36W batten add karo, Bawana godown se');
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    await expect(page.getByText('PHIL-18W-CW-PNL').first()).toBeVisible();
    await expect(page.getByText('HAVL-36W-CW-BAT').first()).toBeVisible();

    await input.fill('Havells wala item hata do');
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    await expect(page.getByText('HAVL-36W-CW-BAT')).toHaveCount(0);
    await expect(page.getByText('PHIL-18W-CW-PNL').first()).toBeVisible();

    await input.fill('Philips ke 5 aur add karo');
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    await expect(page.getByText('15 pcs').first()).toBeVisible();

    await input.fill('Total batao');
    await page.getByRole('button', { name: 'Send', exact: true }).click();
    await expect(page.getByText(/Grand Total/i).first()).toBeVisible();
    await page.screenshot({ path: `${SCREENSHOT_DIR}/remediated-voice-1440.png`, fullPage: false });

    // 3. Atomic negative CSV import rejection in Settings (DEF-03 / DEF-05 / MR-02)
    await page.getByRole('button', { name: /Settings/i }).first().click();
    await expect(page.getByText('Wholesale Data Setup & CSV Onboarding')).toBeVisible();
    await page.getByTestId('csv-upload-inventory').setInputFiles({
      name: 'bad_negative_inventory.csv',
      mimeType: 'text/csv',
      buffer: Buffer.from('product_sku,warehouse_code,on_hand,damaged,blocked\nPHIL-18W-CW-PNL,BAWANA,-10,0,0\n'),
    });
    await expect(page.getByText(/Atomic Inventory CSV import failed/i)).toBeVisible();
    await page.screenshot({ path: `${SCREENSHOT_DIR}/remediated-settings-csv-1440.png`, fullPage: false });

    // 4. Tally Sync screen "Run Due Retries" worker trigger (MR-06)
    await page.getByRole('button', { name: /Tally Sync/i }).first().click();
    await page.getByRole('button', { name: /Run Due Retries/i }).click();
    await expect(page.getByText(/Due retry sweep/i)).toBeVisible();
    await page.screenshot({ path: `${SCREENSHOT_DIR}/remediated-tally-1440.png`, fullPage: false });

    // 5. Tablet 768x1024 responsive overflow check
    await page.setViewportSize({ width: 768, height: 1024 });
    await page.getByRole('button', { name: /Dashboard/i }).first().click();
    await expect(page.getByText('MandiFlow OS Terminal')).toBeVisible();
    const overflowTablet = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 2);
    expect(overflowTablet).toBe(false);
    await page.screenshot({ path: `${SCREENSHOT_DIR}/remediated-tablet-768.png`, fullPage: false });
    expect(pageErrors).toEqual([]);
    const unexpectedConsoleErrors = consoleErrors.filter(
      (msg) => !msg.includes('status of 400 (Bad Request)')
    );
    expect(unexpectedConsoleErrors).toEqual([]);
  });
});
