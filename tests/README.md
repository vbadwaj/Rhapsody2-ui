# Running Tests

## Installation

First, install the test dependencies:

```bash
npm install
```

This will install:
- `vitest` - Test runner
- `@vue/test-utils` - Vue component testing utilities
- `jsdom` - DOM environment for tests
- `@vitest/ui` - Visual test UI

## Running Tests

### Watch Mode (Development)
```bash
npm test
```
Runs tests in watch mode - automatically reruns when files change.

### Run Once (CI Mode)
```bash
npm run test:run
```
Runs all tests once and exits. Use this for CI/CD pipelines.

### Visual UI
```bash
npm run test:ui
```
Opens a web interface at `http://localhost:51204/__vitest__/` where you can:
- See test results visually
- Filter and search tests
- See coverage reports
- Debug failing tests

### Coverage Report
```bash
npm run test:coverage
```
Generates a coverage report showing which code is tested.

## Test Structure

```
tests/
  setup.js                    # Test configuration and global mocks
  unit/
    components/
      MutagenForm.test.js     # MutagenForm component tests
    lib/
      uniprot.test.js         # Utility function tests (to be created)
```

## What's Tested

The `MutagenForm.test.js` file covers:

✅ **Email Validation**
- Valid email formats
- Invalid email formats
- Error message display
- Input styling

✅ **UniProt ID Validation**
- 6-character IDs (P12345)
- 10-character IDs (A0A023GPI8)
- Invalid formats
- Auto-uppercase normalization

✅ **Form Submission**
- Submit button state
- Form validation
- Blocking when advanced settings open

✅ **Advanced Settings Toggle**
- Open/close functionality
- Button text updates
- Done button

✅ **PDB File Validation**
- Valid extensions (.pdb, .ent, .cif, .mmcif)
- Invalid extensions
- File size limits (10MB)
- Case-insensitive extensions

✅ **Range Validation**
- Start < end requirement
- Minimum 5 residues
- Maximum 1400 residues
- Valid ranges

✅ **Chain Validation**
- Valid chains (A, B)
- Invalid chains
- Case-insensitive

✅ **File Upload Handling**
- File selection
- File name display
- File clearing

## Next Steps

1. **Install dependencies**: `npm install`
2. **Run tests**: `npm test`
3. **Add more tests** as you develop new features

## Troubleshooting

### "Cannot find module '@/components/MutagenForm'"
Make sure `vite.config.js` has the alias configured (already done).

### "document is not defined"
Make sure `environment: 'jsdom'` is set in `vite.config.js` (already done).

### Tests are slow
- Use `vi.mock()` to mock heavy dependencies
- Use `vi.useFakeTimers()` for timer-based code
- Avoid real network calls (use mocks)


