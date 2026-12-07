#include "soem_test.hpp"
int main(int argc, char** argv) {
    return commissioning::run_test(commissioning::Kind::Galvo, argc, argv);
}
