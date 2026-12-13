package sample;

import static org.testng.Assert.assertTrue;

import org.testng.annotations.Factory;
import org.testng.annotations.Test;

/** A @Factory that makes two instances, so each test method runs twice under one name. */
public class FactoryTest {
    private final int instance;

    @Factory(dataProvider = "instances")
    public FactoryTest(int instance) {
        this.instance = instance;
    }

    @org.testng.annotations.DataProvider
    public static Object[][] instances() {
        return new Object[][] {{1}, {2}};
    }

    @Test
    public void perInstance() {
        assertTrue(instance > 0);
    }
}
