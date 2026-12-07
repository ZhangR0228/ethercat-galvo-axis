#include "soem_test.hpp"
int main(int argc, char** argv) {
    return commissioning::run_test(commissioning::Kind::Joint, argc, argv);
}
