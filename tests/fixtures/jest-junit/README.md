# jest-junit fixture

Unlike the other fixtures, `junit.xml` here was written by hand, not produced by a run.
It follows the output that the jest-junit README documents for its default options:

- `<testsuite name>` is the title of the file's top-level `describe` (`suiteNameTemplate: "{title}"`).
- `classname` and `name` are both `"{classname} {title}"`: the `describe` titles joined by a
  space, then the test title. With no `describe`, the value starts with a space.
- `test.each` cases carry their interpolated values in the title and have no index.
- `test.skip` and `test.todo` produce `<skipped/>`.

Replace it with output from a real `jest --reporters=default --reporters=jest-junit` run of a
matching suite once one is available.
