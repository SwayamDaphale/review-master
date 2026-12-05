import type { ApiClient } from './client';
import { FIXTURES, type Fixture } from './mockData';
import {
  ApiError,
  type CaptureDetail,
  type CaptureSummary,
  type Category,
  type ChatConversationDetail,
  type ChatConversationSummary,
  type ChatSendResponse,
  type ComparisonResult,
  type ComparisonVerdict,
  type ExtractedSmartphone,
  type MatchResult,
  type PriceHistory,
  type ProductDetail,
  type ProductSummary,
  type VariantView,
} from '../types/api';
import type { ParsedIdentifier } from '../lib/identifiers';

const mockConversations: ChatConversationDetail[] = [];

const LATENCY =
  import.meta.env.MODE === 'test' ? 0 : Number(import.meta.env.VITE_MOCK_LATENCY_MS ?? 180);

const wait = (): Promise<void> =>
  LATENCY > 0 ? new Promise((resolve) => setTimeout(resolve, LATENCY)) : Promise.resolve();

const clone = <T>(value: T): T => JSON.parse(JSON.stringify(value)) as T;

function summary(f: Fixture): ProductSummary {
  return {
    product: f.product,
    variant: f.variant,
    evaluation: f.evaluation,
    price: f.price,
    match_state: f.match_state,
  };
}

function view(f: Fixture): VariantView {
  return {
    product: f.product,
    variant: f.variant,
    match_state: f.match_state,
    specs: f.specs,
    evaluation: f.evaluation,
    explanation: f.explanation,
    community: f.community,
    expert: f.expert,
    offers: f.offers,
    marketplace_rating: f.rating,
    sample: true,
  };
}

function findVariant(id: string): Fixture {
  const f = FIXTURES.find((x) => x.variant.id === id);
  if (!f) throw new ApiError('not_found', 'This product variant was not found.');
  return f;
}

const norm = (s: string | null | undefined) => (s ?? '').toLowerCase().replace(/\s+/g, ' ').trim();

export const mockApi: ApiClient = {
  async listProducts(category?: Category) {
    await wait();
    return clone(FIXTURES.filter((f) => !category || f.product.category === category).map(summary));
  },

  async searchProducts(query: string, category?: Category) {
    await wait();
    const tokens = norm(query).split(' ').filter(Boolean);
    const rows = FIXTURES.filter((f) => !category || f.product.category === category).filter((f) => {
      if (tokens.length === 0) return true;
      const haystack = norm(
        `${f.product.name} ${f.product.manufacturer} ${f.product.model} ${f.variant.label} ${f.product.asin ?? ''}`,
      );
      return tokens.every((t) => haystack.includes(t));
    });
    return clone(rows.map(summary));
  },

  async lookupIdentifier(parsed: ParsedIdentifier): Promise<MatchResult> {
    await wait();
    if (parsed.kind === 'text') {
      return { match_state: 'unmatched', candidates: [], reason: 'This is not a product link or product ID.' };
    }
    if (parsed.kind === 'url' && !/(^|\.)amazon\.in$/i.test(parsed.host)) {
      return {
        match_state: 'unmatched',
        candidates: [],
        reason: 'Only Amazon India links are supported for now.',
      };
    }
    const asin = parsed.asin;
    if (!asin) {
      return { match_state: 'unmatched', candidates: [], reason: 'No product ID was found in this link.' };
    }
    const hits = FIXTURES.filter((f) => f.product.asin === asin);
    if (hits.length === 0) {
      return {
        match_state: 'unmatched',
        candidates: [],
        reason: `No evaluation exists yet for product ID ${asin}.`,
      };
    }
    const first = hits[0] as Fixture;
    return {
      match_state: first.match_state,
      candidates: clone(hits.map(summary)),
      reason: 'Matched by marketplace product ID.',
    };
  },

  async getProduct(productId: string): Promise<ProductDetail> {
    await wait();
    const rows = FIXTURES.filter((f) => f.product.id === productId);
    const first = rows[0];
    if (!first) throw new ApiError('not_found', 'This product was not found.');
    return clone({ product: first.product, variants: rows.map((r) => r.variant) });
  },

  async getVariantView(variantId: string) {
    await wait();
    return clone(view(findVariant(variantId)));
  },

  async getPriceHistory(variantId: string): Promise<PriceHistory> {
    await wait();
    return clone(findVariant(variantId).history);
  },

  async getSummaries(variantIds: string[]) {
    await wait();
    const rows = variantIds
      .map((id) => FIXTURES.find((f) => f.variant.id === id))
      .filter((f): f is Fixture => f !== undefined);
    return clone(rows.map(summary));
  },

  async compare(variantIds: string[]): Promise<ComparisonResult> {
    await wait();
    if (variantIds.length < 2) throw new ApiError('too_few', 'Choose at least two products to compare.');
    if (variantIds.length > 3) throw new ApiError('too_many', 'You can compare up to three products at a time.');
    const rows = variantIds.map(findVariant);
    const category = (rows[0] as Fixture).product.category;
    if (rows.some((r) => r.product.category !== category)) {
      throw new ApiError(
        'different_categories',
        'These products are in different categories. Compare products from the same category.',
      );
    }
    return clone({ session_id: `mock-${variantIds.join('-')}`, category, items: rows.map(summary), views: rows.map(view) });
  },

  async getComparisonVerdict(
    sessionId: string,
    options?: { use_case?: string; priorities?: string[] },
  ): Promise<ComparisonVerdict> {
    await wait();
    const priority = options?.priorities?.[0] || 'balanced';
    return {
      session_id: sessionId,
      status: 'ready',
      recommended_variant_id: 'v-ssd-1tb',
      recommended_sku_label: 'Sample Portable SSD 1 TB (1 TB)',
      headline: `Recommended for ${options?.use_case || 'general use'} (${priority})`,
      use_case: options?.use_case ?? null,
      priorities: options?.priorities ?? [],
      assumptions: options?.use_case ? [] : ['Balanced upfront price and capacity based on sample data.'],
      reasons: [
        {
          claim: 'Lower upfront price in sample offers',
          variant_id: 'v-ssd-1tb',
          fact_key: 'offer.current_price',
          fact_label: 'Observed Price',
          exact_value: 'INR 7,499',
          source_reference: null,
        },
      ],
      main_tradeoff: 'Smaller capacity than the 2 TB variant.',
      missing_or_conflicting_evidence: ['Sustained write speed is not independently measured on the 1 TB sample.'],
      derived_metrics: [],
    };
  },

  async listChatConversations(): Promise<ChatConversationSummary[]> {
    await wait();
    return clone(mockConversations.map(({ messages: _m, context_snapshot: _c, ...rest }) => rest));
  },

  async getChatConversation(conversationId: string): Promise<ChatConversationDetail> {
    await wait();
    const found = mockConversations.find((c) => c.id === conversationId);
    if (!found) throw new ApiError('not_found', 'Conversation not found.');
    return clone(found);
  },

  async sendChatMessage(payload: {
    conversation_id?: string;
    message: string;
    mode: 'discovery' | 'comparison';
    comparison_session_id?: string;
  }): Promise<ChatSendResponse> {
    await wait();
    const now = new Date().toISOString();
    let conv = payload.conversation_id
      ? mockConversations.find((c) => c.id === payload.conversation_id)
      : undefined;
    const evicted: string[] = [];

    if (!conv) {
      conv = {
        id: `mock-chat-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
        mode: payload.mode,
        title: payload.message.slice(0, 80),
        comparison_session_id: payload.comparison_session_id ?? null,
        context_label:
          payload.mode === 'comparison'
            ? 'Comparing selected products'
            : `Discovery: ${payload.message.slice(0, 50)}`,
        last_activity_at: now,
        created_at: now,
        context_snapshot: {},
        messages: [],
      };
      mockConversations.unshift(conv);
      while (mockConversations.length > 3) {
        const removed = mockConversations.pop();
        if (removed) evicted.push(removed.id);
      }
    }

    conv.last_activity_at = now;
    conv.messages.push({
      id: `u-${Date.now()}`,
      role: 'user',
      content: payload.message,
      shortlist: [],
      created_at: now,
    });
    const assistantMsg = {
      id: `a-${Date.now()}`,
      role: 'assistant' as const,
      content:
        payload.mode === 'comparison'
          ? `Sample comparison answer for "${payload.message}".`
          : `Sample discovery shortlist for "${payload.message}".`,
      shortlist:
        payload.mode === 'discovery'
          ? [
              {
                candidate_id: 'cand_sample_1',
                rank: 1,
                product_name: 'Sample Portable SSD 1 TB',
                variant_label: '1TB',
                variant_state: 'resolved' as const,
                listing_id: 'B0SAMPLE1',
                observed_price: 7499,
                currency: 'INR',
                price_status: 'confirmed' as const,
                source_url: 'https://www.amazon.in/dp/B0SAMPLE1',
                availability: 'In stock',
                why_it_fits: 'Under ₹8,000 and suitable for photo backups.',
                tradeoff_or_missing: 'Sustained write speed is not independently measured.',
                caveats: [],
              },
            ]
          : [],
      created_at: now,
    };
    conv.messages.push(assistantMsg);
    return clone({ conversation: conv, assistant_message: assistantMsg, evicted_conversation_ids: evicted });
  },

  async deleteChatConversation(conversationId: string): Promise<void> {
    await wait();
    const idx = mockConversations.findIndex((c) => c.id === conversationId);
    if (idx >= 0) mockConversations.splice(idx, 1);
  },

  async listMyCaptures(): Promise<CaptureSummary[]> {
    await wait();
    return [];
  },

  async getCaptureDetail(captureId: string): Promise<CaptureDetail> {
    await wait();
    throw new ApiError('not_found', `Capture ${captureId} not found in demo mode.`);
  },

  async retryCapture(captureId: string): Promise<CaptureDetail> {
    await wait();
    throw new ApiError('not_found', `Capture ${captureId} not found in demo mode.`);
  },

  async compareCaptures(captureIds: string[]): Promise<ComparisonResult> {
    return this.compare(captureIds);
  },

  async matchExtracted(x: ExtractedSmartphone): Promise<MatchResult> {
    await wait();
    const brand = norm(x.brand);
    const model = norm(x.model_name);
    const sameModel = FIXTURES.filter(
      (f) => norm(f.product.manufacturer) === brand && norm(f.product.model) === model,
    );
    if (sameModel.length === 0) {
      return {
        match_state: 'unmatched',
        candidates: [],
        reason: 'This model is not in the catalogue yet, so there is no evaluation to show.',
      };
    }
    const cfg = (f: Fixture, key: 'ram_gb' | 'storage_gb') => f.variant.configuration[key];
    const exact = sameModel.filter(
      (f) =>
        (x.storage_gb === null || cfg(f, 'storage_gb') === x.storage_gb) &&
        (x.ram_gb === null || cfg(f, 'ram_gb') === undefined || cfg(f, 'ram_gb') === x.ram_gb),
    );
    if (exact.length === 1) {
      const hit = exact[0] as Fixture;
      const processorClear = x.processor !== null && norm(x.processor) !== 'others';
      const certain =
        x.storage_gb !== null && (x.ram_gb !== null || cfg(hit, 'ram_gb') === undefined) && processorClear;
      return {
        match_state: certain ? 'confirmed' : 'probable',
        candidates: clone([summary(hit)]),
        reason: certain
          ? 'Brand, model, memory, storage and processor all match one catalogue variant.'
          : 'Brand, model and storage match, but some details (memory or processor) were not captured clearly. The match is not confirmed.',
      };
    }
    return {
      match_state: 'ambiguous',
      candidates: clone(sameModel.map(summary)),
      reason: 'The model matches, but more than one variant could fit. Choose the right one.',
    };
  },

  async getCatalogProducts(params) {
    await wait();
    const rows = FIXTURES.filter((f) => !params?.category || f.product.category === params.category);
    const items = rows.map((f) => ({
      id: f.product.id,
      name: f.product.name,
      manufacturer: f.product.manufacturer,
      category: f.product.category,
      mpn: null,
      generation: null,
    }));
    return { items: clone(items), next_cursor: null };
  },

  async getCatalogProductDetail(productId: string) {
    await wait();
    const rows = FIXTURES.filter((f) => f.product.id === productId);
    const first = rows[0];
    if (!first) throw new ApiError('not_found', 'Product not found');
    return clone({
      product: {
        id: first.product.id,
        name: first.product.name,
        manufacturer: first.product.manufacturer,
        category: first.product.category,
        mpn: null,
        generation: null,
      },
      variants: rows.map((r) => ({
        id: r.variant.id,
        product_id: r.product.id,
        configuration: r.variant.configuration,
        label: r.variant.label,
      })),
    });
  },

  async createImportToken(_payload: { job_id?: string; listing_id?: string; context_data?: Record<string, unknown> }) {
    await wait();
    return {
      import_code: 'demo_import_code_' + Math.random().toString(36).substring(2),
      expires_at: new Date(Date.now() + 15 * 60 * 1000).toISOString(),
    };
  },

  async consumeImportToken(importCode: string) {
    await wait();
    if (!importCode) throw new ApiError('bad_request', 'Import code required');
    return {
      status: 'consumed',
      job_id: 'demo-job-id',
      listing_id: 'demo-listing-id',
      context: JSON.stringify({ source: 'demo' }),
      job_status: 'completed',
      payload: FIXTURES[0],
      consumed_at: new Date().toISOString(),
    };
  },
};
