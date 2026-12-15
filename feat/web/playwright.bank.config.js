import { defineConfig, devices } from '@playwright/test';
import base from './playwright.config.js';

// Optional matrix for problem-bank layout and interactions across browser engines.
export default defineConfig({
  ...base,
  testMatch: 'member-problem-bank.spec.js',
  projects: [
    ...base.projects,
    {
      name: 'firefox',
      use: { ...devices['Desktop Firefox'], launchOptions: {} },
    },
    {
      name: 'webkit',
      use: { ...devices['Desktop Safari'], launchOptions: {} },
    },
    {
      name: 'ios',
      use: { ...devices['iPhone 13'], launchOptions: {} },
    },
  ],
});
