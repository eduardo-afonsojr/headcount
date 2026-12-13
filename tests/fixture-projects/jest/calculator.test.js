// Sample suite for the jest-junit fixtures. Each test covers one naming or outcome case.
const add = (a, b) => a + b;

let flakyCalls = 0;

describe('calculator', () => {
  test('adds two numbers', () => {
    expect(add(1, 2)).toBe(3);
  });

  test.each([
    [1, 2, 3],
    [0, 0, 0],
    [-1, 1, 0],
  ])('adds %i + %i', (a, b, expected) => {
    expect(add(a, b)).toBe(expected);
  });

  test.skip('divides', () => {});

  test.todo('multiplies');

  test('fails', () => {
    expect(add(2, 2)).toBe(5);
  });

  describe('nested group', () => {
    test('works inside a nested describe', () => {
      expect(true).toBe(true);
    });
  });

  describe('with retries', () => {
    jest.retryTimes(2);

    test('passes on the second attempt', () => {
      flakyCalls += 1;
      expect(flakyCalls).toBeGreaterThan(1);
    });
  });
});

test('top-level test without describe', () => {
  expect(add(0, 1)).toBe(1);
});
