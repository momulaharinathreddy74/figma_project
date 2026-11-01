# AI Explanations for Component Hover

When users hover over classified components in the UI, they can request an AI-powered explanation of what the component is and whether the classification looks correct.

## How It Works

The backend's `component_info.py` module generates plain-language explanations using either:
- **Groq API** (preferred, faster, free tier available)
- **Anthropic Claude API** (fallback)

## Configuration

### Option 1: Use Groq (Recommended)

1. Get a free API key from https://console.groq.com/keys
2. Add to `backend/.env`:
   ```bash
   GROQ_API_KEY=gsk_your_api_key_here
   ```
3. Install the Groq package (already done):
   ```bash
   pip install groq
   ```

**Models available:**
- `llama-3.3-70b-versatile` (default) - Fast, accurate
- `llama-3.1-8b-instant` - Ultra fast
- `mixtral-8x7b-32768` - Good for longer context

To change the model:
```bash
GROQ_MODEL=llama-3.1-8b-instant
```

### Option 2: Use Anthropic Claude

1. Get an API key from https://console.anthropic.com
2. Add to `backend/.env`:
   ```bash
   ANTHROPIC_API_KEY=sk-ant-your_api_key_here
   ```
3. Install the Anthropic package:
   ```bash
   pip install anthropic
   ```

**Note:** If both `GROQ_API_KEY` and `ANTHROPIC_API_KEY` are set, Groq will be used.

## Usage in the UI

1. Classify a design (click "Classify" button)
2. View the components in the Source panel
3. **Hover over a component** in the list
4. A tooltip/popover will show:
   - Basic facts (size, position, text content, layers)
   - Classification info (label, confidence, alternatives)
   - **AI Explanation** (if API key is configured)

The AI explanation describes:
- What the component is and what it shows
- Whether the classifier's label looks correct
- What label would fit better (if classification seems wrong)

## Example Response

```
This is a KPI card showing a metric labeled "Total Orders" with a value of 
$2,845 and a +12% trend indicator. The component includes 3 text layers and 
displays numerical data prominently. The classifier's label of "kpi_card" is 
correct - this matches the typical pattern of a key performance indicator card 
with a headline metric, value, and trend.
```

## API Endpoint

The explanation is generated via:
```
GET /api/designs/{design_id}/components/{node_id}/explain
```

Returns:
```json
{
  "explanation": "The AI-generated explanation text...",
  "facts": {
    "geometry": {...},
    "content": {...},
    "classification": {...}
  }
}
```

## Troubleshooting

### "The AI explanation needs the 'groq' package"
```bash
cd backend
source .venv311/bin/activate
pip install groq
```

### "The API key was refused"
- Check that your `GROQ_API_KEY` in `.env` is correct
- Make sure there are no extra spaces or quotes
- Verify the key is active at https://console.groq.com/keys

### "The AI did not answer in time"
- Try again - API might be temporarily slow
- Consider switching to a faster model like `llama-3.1-8b-instant`

### Feature not showing in UI
- Restart the backend server after updating `.env`
- Check browser console for errors
- Verify the classify step completed successfully

## Cost & Rate Limits

### Groq (Free Tier)
- **Free**: 14,400 requests/day
- Very fast response times
- Good for development and small projects

### Anthropic Claude
- **Paid**: ~$0.01 per explanation
- Slightly slower but very accurate
- Better for production with budget

## Disabling AI Explanations

Simply don't set `GROQ_API_KEY` or `ANTHROPIC_API_KEY`. The hover tooltip will still show the component facts, just without the AI-generated explanation.
