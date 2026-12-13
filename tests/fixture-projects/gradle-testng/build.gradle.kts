plugins {
    java
}

repositories {
    mavenCentral()
}

dependencies {
    testImplementation("org.testng:testng:7.12.0")
}

tasks.test {
    // useDefaultListeners also writes TestNG's own JUnit XML (junitreports/).
    useTestNG {
        useDefaultListeners = true
    }
    ignoreFailures = true
}
