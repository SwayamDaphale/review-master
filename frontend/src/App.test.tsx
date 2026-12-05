import { describe, expect, it, vi } from 'vitest';
import { fireEvent, screen, waitFor } from '@testing-library/react';
import App from './App';
import { api } from './api';
import { renderWithProviders } from './test/utils';
import { ADMIN_PASSWORD } from './lib/adminAuth';
import { STORAGE_KEYS, writeStored } from './lib/storage';

vi.mock('./auth/google', async (importOriginal) => {
  const original = await importOriginal<typeof import('./auth/google')>();
  return { ...original, isGoogleConfigured: () => false };
});

describe('public site', () => {
  it('shows the landing page headline', async () => {
    renderWithProviders(<App />, '/');
    expect(await screen.findByRole('heading', { level: 1, name: /Stop trusting fake 5-star reviews/ })).toBeInTheDocument();
  });

  it('toggles between light and dark mode', async () => {
    renderWithProviders(<App />, '/');
    const btn = await screen.findByRole('button', { name: /switch to (dark|light) mode/i });
    const before = document.documentElement.getAttribute('data-theme');
    fireEvent.click(btn);
    await waitFor(() => expect(document.documentElement.getAttribute('data-theme')).not.toBe(before));
  });
});

describe('app pages', () => {
  it('shows the score, confidence and an AI-labelled summary for a product', async () => {
    renderWithProviders(<App />, '/app/products/p-galaxy-s25-ultra?v=v-s25u-12-256');
    expect(await screen.findByRole('heading', { level: 1, name: 'Samsung Galaxy S25 Ultra' })).toBeInTheDocument();
    expect(await screen.findAllByText('Limited confidence')).not.toHaveLength(0);
    expect(screen.getAllByText('AI grounded summary').length).toBeGreaterThan(0);
  });

  it('withholds the score when evidence is insufficient', async () => {
    renderWithProviders(<App />, '/app/products/p-sample-phone-c?v=v-phone-c-8-128');
    expect(await screen.findByText(/withheld because there is not enough evidence/i)).toBeInTheDocument();
    expect(screen.getAllByText('Not scored').length).toBeGreaterThan(0);
  });

  it('blocks a cross-category comparison with a clear message', async () => {
    renderWithProviders(<App />, '/app/compare?ids=v-s25u-12-256,v-ssd-1tb');
    expect(await screen.findByText(/different categories/i)).toBeInTheDocument();
  });

  it('renders 1 TB and 2 TB SSD comparison with units and without duplicating already-formatted units', async () => {
    renderWithProviders(<App />, '/app/compare?ids=v-ssd-1tb,v-ssd-2tb');
    expect((await screen.findAllByText(/1 TB/)).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/2 TB/).length).toBeGreaterThan(0);
    expect(screen.queryByText(/1 TB TB/i)).not.toBeInTheDocument();

    const getVerdictBtn = screen.getByRole('button', { name: 'Get verdict' });
    expect(getVerdictBtn).toBeInTheDocument();
    fireEvent.click(getVerdictBtn);
    expect(await screen.findByText('Recommended')).toBeInTheDocument();
    expect(screen.getByText(/Lower upfront price in sample offers/i)).toBeInTheDocument();

    // Ask AI inline box is available directly below the table even before/without verdict
    expect(screen.getByRole('heading', { level: 2, name: 'Have a question about these products?' })).toBeInTheDocument();
    const compareAskInput = screen.getByPlaceholderText('Ask about this comparison…');
    fireEvent.change(compareAskInput, { target: { value: 'What about the second one?' } });
    fireEvent.submit(compareAskInput.closest('form')!);
    expect(await screen.findByRole('dialog', { name: 'Ask AI assistant' })).toBeInTheDocument();
    expect(await screen.findByText(/Sample comparison answer/i)).toBeInTheDocument();
  });

  it('opens the shared Ask AI drawer from the floating launcher on general pages', async () => {
    renderWithProviders(<App />, '/');
    const launcher = await screen.findByRole('button', { name: 'Ask AI' });
    fireEvent.click(launcher);
    expect(await screen.findByRole('dialog', { name: 'Ask AI assistant' })).toBeInTheDocument();
    expect(screen.getByText(/Recent conversations \(max 3; 4th replaces oldest\)/i)).toBeInTheDocument();
  });

  it('sends a signed-out visitor to sign in before Saved', async () => {
    renderWithProviders(<App />, '/app/saved');
    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument();
  });

  it('offers a demo account when Google sign-in is not configured', async () => {
    renderWithProviders(<App />, '/login');
    const demo = await screen.findByRole('button', { name: /continue with a demo account/i });
    fireEvent.click(demo);
    expect(await screen.findByRole('heading', { level: 1, name: /Compare products/i })).toBeInTheDocument();
  });

  it('hides Explore, Saved, and Import from shopper navigation and links logo to landing', async () => {
    renderWithProviders(<App />, '/app/compare');
    expect(screen.queryByRole('link', { name: 'Explore' })).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Saved' })).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Import' })).not.toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Review Master home' })).toHaveAttribute('href', '/');
    expect(await screen.findByText(/No active product captures found/i)).toBeInTheDocument();
  });

  it('shows Recent captures section on Compare page and marks different categories incompatible', async () => {
    const spy = vi.spyOn(api as Required<typeof api>, 'listMyCaptures').mockResolvedValueOnce([
      {
        id: 'cap-ssd-1',
        marketplace: 'amazon.in',
        source_url: 'https://www.amazon.in/dp/B0SSD1',
        title: 'SanDisk Portable SSD',
        variant_label: '1TB',
        category_key: 'external_ssd',
        status: 'ready',
        expires_at: new Date(Date.now() + 86_400_000).toISOString(),
        created_at: new Date().toISOString(),
      },
      {
        id: 'cap-phone-1',
        marketplace: 'amazon.in',
        source_url: 'https://www.amazon.in/dp/B0PHONE1',
        title: 'Karbonn Rebel PRO',
        variant_label: 'Standard',
        category_key: 'smartphone',
        status: 'ready',
        expires_at: new Date(Date.now() + 86_400_000).toISOString(),
        created_at: new Date().toISOString(),
      },
    ]);

    renderWithProviders(<App />, '/app/compare?captures=cap-ssd-1');
    expect(await screen.findByRole('region', { name: 'Recent captures' })).toBeInTheDocument();
    expect(screen.getByText('SanDisk Portable SSD')).toBeInTheDocument();
    expect(screen.getByText('Karbonn Rebel PRO')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Added' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Different category' })).toBeDisabled();
    spy.mockRestore();
  });

  it('shows what an import captured and what it did not', async () => {
    renderWithProviders(<App />, '/app/import');
    fireEvent.click(await screen.findByRole('button', { name: /iPhone sample/i }));
    expect(await screen.findByText(/Probable match/)).toBeInTheDocument();
    expect(screen.getAllByText('Not captured').length).toBeGreaterThan(0);
  });
});

describe('admin', () => {
  it('rejects a wrong password and accepts the right one', async () => {
    renderWithProviders(<App />, '/admin');
    const input = await screen.findByLabelText('Password');
    fireEvent.change(input, { target: { value: 'definitely-wrong' } });
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/not correct/i);

    fireEvent.change(screen.getByLabelText('Password'), { target: { value: ADMIN_PASSWORD } });
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }));
    expect(await screen.findByRole('heading', { level: 1, name: 'Overview' })).toBeInTheDocument();
  });

  it('keeps Publish disabled until a model meets the rules', async () => {
    writeStored(STORAGE_KEYS.adminSession, { expiresAt: new Date(Date.now() + 3_600_000).toISOString() });
    renderWithProviders(<App />, '/admin/models');
    const buttons = await screen.findAllByRole('button', { name: 'Publish this version' });
    expect(buttons).toHaveLength(3);
    buttons.forEach((b) => expect(b).toBeDisabled());
    expect(screen.getAllByText(/weights are not set/).length).toBe(3);
  });
});
