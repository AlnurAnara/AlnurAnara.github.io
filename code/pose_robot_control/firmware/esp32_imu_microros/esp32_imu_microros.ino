/*
 * ESP32 + MPU6050 gesture glove for ROS 2 (micro-ROS over USB serial)
 *
 * Publishes  : imu/data_raw  (sensor_msgs/msg/Imu)  at 50 Hz
 * Subscribes : robot_mode    (std_msgs/msg/Int32)   0 = stopped (LED off),
 *                                                   1 = moving  (LED on),
 *                                                   2 = emergency stop (LED blinks fast)
 *
 * Wiring (MPU6050 -> ESP32 DevKit):
 *   VCC -> 3V3   GND -> GND   SDA -> GPIO21   SCL -> GPIO22
 *
 * Arduino IDE setup:
 *   Board   : "ESP32 Dev Module" (esp32 board package by Espressif)
 *   Library : micro_ros_arduino (humble release, add as .ZIP library)
 *   Library : MPU6050_tockn (Library Manager)
 *
 * PC side:  ros2 run micro_ros_agent micro_ros_agent serial --dev /dev/ttyUSB0 -b 115200
 * The sketch waits for the agent and reconnects automatically, so the order
 * in which you start the ESP32 and the agent does not matter.
 *
 * Based on the idea of MechaMind-Labs/microros-gesture-robot (MIT licence).
 */

#include <micro_ros_arduino.h>
#include <Wire.h>
#include <MPU6050_tockn.h>

#include <rcl/rcl.h>
#include <rclc/rclc.h>
#include <rclc/executor.h>
#include <rmw_microros/rmw_microros.h>
#include <sensor_msgs/msg/imu.h>
#include <std_msgs/msg/int32.h>

#define LED_PIN 2              // on-board LED on most ESP32 DevKits
#define SDA_PIN 21
#define SCL_PIN 22
#define PUBLISH_PERIOD_MS 20   // 50 Hz
#define G_TO_MS2 9.80665
#define DEG_TO_RADS (PI / 180.0)

#define RCCHECK(fn) { rcl_ret_t rc = fn; if (rc != RCL_RET_OK) { return false; } }
#define EXECUTE_EVERY_N_MS(MS, X) do { static int64_t t = -1; \
  if (t == -1) { t = uxr_millis(); } \
  if ((int32_t)(uxr_millis() - t) > MS) { X; t = uxr_millis(); } } while (0)

MPU6050 mpu(Wire);

rcl_allocator_t allocator;
rclc_support_t support;
rcl_node_t node;
rcl_publisher_t imu_pub;
rcl_subscription_t mode_sub;
rcl_timer_t timer;
rclc_executor_t executor;

sensor_msgs__msg__Imu imu_msg;
std_msgs__msg__Int32 mode_msg;
volatile int32_t robot_mode = 0;

enum AgentState { WAITING_AGENT, AGENT_AVAILABLE, AGENT_CONNECTED, AGENT_DISCONNECTED };
AgentState state = WAITING_AGENT;

// ---------------------------------------------------------------- callbacks
void timer_callback(rcl_timer_t *t, int64_t /*last_call_time*/) {
  if (t == NULL) return;
  int64_t now_ns = rmw_uros_epoch_nanos();   // time synced with the PC
  imu_msg.header.stamp.sec = (int32_t)(now_ns / 1000000000LL);
  imu_msg.header.stamp.nanosec = (uint32_t)(now_ns % 1000000000LL);

  imu_msg.linear_acceleration.x = mpu.getAccX() * G_TO_MS2;
  imu_msg.linear_acceleration.y = mpu.getAccY() * G_TO_MS2;
  imu_msg.linear_acceleration.z = mpu.getAccZ() * G_TO_MS2;
  imu_msg.angular_velocity.x = mpu.getGyroX() * DEG_TO_RADS;
  imu_msg.angular_velocity.y = mpu.getGyroY() * DEG_TO_RADS;
  imu_msg.angular_velocity.z = mpu.getGyroZ() * DEG_TO_RADS;

  rcl_publish(&imu_pub, &imu_msg, NULL);
}

void mode_callback(const void *msg_in) {
  const std_msgs__msg__Int32 *m = (const std_msgs__msg__Int32 *)msg_in;
  robot_mode = m->data;
}

// ------------------------------------------------------- entity management
bool create_entities() {
  allocator = rcl_get_default_allocator();
  RCCHECK(rclc_support_init(&support, 0, NULL, &allocator));
  RCCHECK(rclc_node_init_default(&node, "esp32_imu_glove", "", &support));
  RCCHECK(rclc_publisher_init_best_effort(
      &imu_pub, &node, ROSIDL_GET_MSG_TYPE_SUPPORT(sensor_msgs, msg, Imu), "imu/data_raw"));
  RCCHECK(rclc_subscription_init_default(
      &mode_sub, &node, ROSIDL_GET_MSG_TYPE_SUPPORT(std_msgs, msg, Int32), "robot_mode"));
  RCCHECK(rclc_timer_init_default(&timer, &support, RCL_MS_TO_NS(PUBLISH_PERIOD_MS), timer_callback));
  executor = rclc_executor_get_zero_initialized_executor();
  RCCHECK(rclc_executor_init(&executor, &support.context, 2, &allocator));
  RCCHECK(rclc_executor_add_timer(&executor, &timer));
  RCCHECK(rclc_executor_add_subscription(&executor, &mode_sub, &mode_msg, &mode_callback, ON_NEW_DATA));
  rmw_uros_sync_session(1000);               // sync clock with the agent
  return true;
}

void destroy_entities() {
  rmw_context_t *rmw_context = rcl_context_get_rmw_context(&support.context);
  (void)rmw_uros_set_context_entity_destroy_session_timeout(rmw_context, 0);
  rcl_publisher_fini(&imu_pub, &node);
  rcl_subscription_fini(&mode_sub, &node);
  rcl_timer_fini(&timer);
  rclc_executor_fini(&executor);
  rcl_node_fini(&node);
  rclc_support_fini(&support);
}

// -------------------------------------------------------------------- LED
void update_led() {
  if (state != AGENT_CONNECTED) {            // slow blink: waiting for PC
    digitalWrite(LED_PIN, (millis() / 1000) % 2);
  } else if (robot_mode == 2) {              // emergency stop: fast blink
    digitalWrite(LED_PIN, (millis() / 100) % 2);
  } else {
    digitalWrite(LED_PIN, robot_mode == 1 ? HIGH : LOW);
  }
}

// ------------------------------------------------------------- setup/loop
void setup() {
  pinMode(LED_PIN, OUTPUT);
  set_microros_transports();                 // USB serial, 115200 baud

  Wire.begin(SDA_PIN, SCL_PIN);
  mpu.begin();
  mpu.calcGyroOffsets(false);  // false = do not print: Serial carries micro-ROS
                               // Keep the glove still for ~3 s after power-on.

  imu_msg.header.frame_id.data = (char *)"imu_link";
  imu_msg.header.frame_id.size = strlen("imu_link");
  imu_msg.header.frame_id.capacity = imu_msg.header.frame_id.size + 1;
  imu_msg.orientation_covariance[0] = -1;    // orientation not provided
}

void loop() {
  mpu.update();                              // read the sensor every loop

  switch (state) {
    case WAITING_AGENT:
      EXECUTE_EVERY_N_MS(500, state = (RMW_RET_OK == rmw_uros_ping_agent(100, 1)) ? AGENT_AVAILABLE : WAITING_AGENT;);
      break;
    case AGENT_AVAILABLE:
      state = create_entities() ? AGENT_CONNECTED : WAITING_AGENT;
      if (state == WAITING_AGENT) destroy_entities();
      break;
    case AGENT_CONNECTED:
      EXECUTE_EVERY_N_MS(500, state = (RMW_RET_OK == rmw_uros_ping_agent(100, 1)) ? AGENT_CONNECTED : AGENT_DISCONNECTED;);
      if (state == AGENT_CONNECTED) rclc_executor_spin_some(&executor, RCL_MS_TO_NS(5));
      break;
    case AGENT_DISCONNECTED:
      destroy_entities();
      robot_mode = 0;
      state = WAITING_AGENT;
      break;
  }
  update_led();
}
