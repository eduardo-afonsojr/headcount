package sample;

import static org.testng.Assert.assertEquals;
import static org.testng.Assert.assertTrue;

import java.util.concurrent.atomic.AtomicInteger;
import org.testng.IRetryAnalyzer;
import org.testng.ITestResult;
import org.testng.SkipException;
import org.testng.annotations.DataProvider;
import org.testng.annotations.Test;

/** Sample suite for the TestNG fixtures. Each test covers one naming or outcome case. */
public class CalculatorTest {
    private static final AtomicInteger FLAKY_CALLS = new AtomicInteger();

    @Test
    public void adds() {
        assertEquals(1 + 2, 3);
    }

    @Test(description = "subtracts two numbers")
    public void subtracts() {
        assertEquals(3 - 2, 1);
    }

    @DataProvider
    public Object[][] cases() {
        return new Object[][] {{1, 2, 3}, {0, 0, 0}, {-1, 1, 0}};
    }

    @Test(dataProvider = "cases")
    public void addCases(int a, int b, int expected) {
        assertEquals(a + b, expected);
    }

    @Test(invocationCount = 3)
    public void repeated() {
        assertTrue(true);
    }

    @Test(enabled = false)
    public void divides() {}

    @Test
    public void runtimeSkip() {
        throw new SkipException("needs a GPU");
    }

    @Test
    public void fails() {
        assertEquals(2 + 2, 5);
    }

    @Test(dependsOnMethods = "fails")
    public void dependsOnFailure() {}

    @Test(retryAnalyzer = RetryOnce.class)
    public void flakyPassesOnRetry() {
        assertTrue(FLAKY_CALLS.incrementAndGet() > 1, "first attempt fails");
    }

    public static class RetryOnce implements IRetryAnalyzer {
        private int attempts;

        @Override
        public boolean retry(ITestResult result) {
            return attempts++ < 1;
        }
    }
}
