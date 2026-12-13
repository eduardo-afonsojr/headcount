describe('strings', () => {
  test('trims [brackets] and spaces', () => {
    expect(' [x] '.trim()).toBe('[x]');
  });
});
