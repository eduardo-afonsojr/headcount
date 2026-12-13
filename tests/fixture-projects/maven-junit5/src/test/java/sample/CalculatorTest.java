package sample;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.concurrent.atomic.AtomicInteger;
import java.util.stream.Stream;
import org.junit.jupiter.api.Assumptions;
import org.junit.jupiter.api.Disabled;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.DynamicTest;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.RepeatedTest;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.TestFactory;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.ValueSource;

/** Sample suite for the Maven Surefire fixtures. Each test covers one naming or outcome case. */
class CalculatorTest {
    private static final AtomicInteger FLAKY_CALLS = new AtomicInteger();

    @Test
    void adds() {
        assertEquals(3, 1 + 2);
    }

    @Test
    @DisplayName("subtracts two numbers")
    void subtracts() {
        assertEquals(1, 3 - 2);
    }

    @ParameterizedTest
    @CsvSource({"1, 2, 3", "0, 0, 0", "-1, 1, 0"})
    void addCases(int a, int b, int expected) {
        assertEquals(expected, a + b);
    }

    @ParameterizedTest
    @ValueSource(strings = {"x", "y"})
    void notBlank(String value) {
        assertTrue(!value.isBlank());
    }

    @ParameterizedTest
    @ValueSource(strings = {"x"})
    void sameArgumentsAsNotBlank(String value) {
        assertEquals(1, value.length());
    }

    @RepeatedTest(3)
    void repeated() {
        assertTrue(true);
    }

    @Test
    @Disabled("not implemented yet")
    void divides() {}

    @Test
    void runtimeSkip() {
        Assumptions.assumeTrue(false, "needs a GPU");
    }

    @Test
    void fails() {
        assertEquals(5, 2 + 2);
    }

    /** Fails on the first attempt; Surefire's rerunFailingTestsCount runs it again. */
    @Test
    void flakyPassesOnRetry() {
        assertTrue(FLAKY_CALLS.incrementAndGet() > 1, "first attempt fails");
    }

    @TestFactory
    Stream<DynamicTest> dynamicChecks() {
        return Stream.of("one", "two").map(word -> DynamicTest.dynamicTest("checks " + word, () -> assertTrue(!word.isEmpty())));
    }

    @Nested
    class WhenNested {
        @Test
        void insideNested() {
            assertTrue(true);
        }
    }
}
